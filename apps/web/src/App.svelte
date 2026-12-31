<script lang="ts">
  import { onMount, tick } from 'svelte'
  import Activity from './lib/Activity.svelte'
  import { plural } from './lib/chapters'
  import { refusal, size } from './lib/format'
  import Now from './lib/Now.svelte'
  import { live as full, next, type View } from './lib/poll'
  import { route, type Tab } from './lib/route'
  import SeriesDetail from './lib/SeriesDetail.svelte'
  import SeriesList from './lib/SeriesList.svelte'
  import Settings from './lib/Settings.svelte'
  import type { Settings as Values, Status } from './lib/types'

  const TABS: [Tab, string][] = [
    ['series', 'Séries'],
    ['activite', 'Activité'],
    ['reglages', 'Réglages'],
  ]

  const TROUBLE = {
    offline: 'Connexion perdue.',
    suwayomi: 'Suwayomi ne répond pas.',
    starting: 'Le service redémarre.',
  }

  let view = $state.raw<View>({ status: null, trouble: '' })
  // Kept through replies that carry none. The open form has its own copy.
  let settings = $state.raw<Values | null>(null)
  let place = $state.raw(route(location.hash))
  let notice = $state('')
  let asked = 0
  let listScroll = 0

  const live = $derived(full(view.status))
  // Wide screens always show a series; phones only the one that was opened.
  const shown = $derived(live?.series.find((s) => s.id === place.id) ?? live?.series[0] ?? null)

  async function read(): Promise<Status | null> {
    try {
      const reply = await fetch('/api/status', { signal: AbortSignal.timeout(15000) })
      return reply.ok ? await reply.json() : null
    } catch {
      return null
    }
  }

  async function refresh() {
    const turn = ++asked
    const reply = await read()
    if (turn !== asked) return // a later read already answered for this one
    view = next(view, reply)
    settings = full(reply)?.settings ?? settings
  }

  /** Send a change; says what went wrong, and shows the result at once. */
  async function change(path: string, body: unknown): Promise<boolean> {
    let status: number | null = null
    try {
      const reply = await fetch(path, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
        signal: AbortSignal.timeout(15000),
      })
      status = reply.status
    } catch {
      // no answer: `status` stays null
    }
    notice = refusal(status)
    await refresh()
    return status === 200
  }

  async function move() {
    const before = place
    if (before.id === null && before.tab === 'series') listScroll = scrollY
    place = route(location.hash)
    notice = ''
    await tick()
    scrollTo(0, place.id === null && place.tab === 'series' ? listScroll : 0)
  }

  onMount(() => {
    let timer: number | undefined
    async function loop() {
      await refresh()
      timer = window.setTimeout(loop, 3000)
    }
    loop()
    return () => window.clearTimeout(timer)
  })
</script>

<svelte:window onhashchange={move} />

<header>
  <nav aria-label="Pages">
    {#each TABS as [tab, name] (tab)}
      <a href="#{tab}" aria-current={place.tab === tab ? 'page' : undefined}>
        {name}{#if tab === 'activite' && live?.totals.today_failed}<small class="bad">{plural(live.totals.today_failed, 'échec')}</small>{/if}
      </a>
    {/each}
    {#if live}<span class="free">{size(live.totals.free)} libres</span>{/if}
  </nav>
  {#if live}<Now {live} />{/if}
  {#if view.trouble}<p class="notice" role="alert">{TROUBLE[view.trouble]} La page montre le dernier état connu.</p>{/if}
  {#if notice}<p class="notice" role="alert">{notice} <button type="button" onclick={() => (notice = '')}>Fermer</button></p>{/if}
</header>

{#if place.tab === 'reglages' && settings && live}
  <main class="page"><Settings {settings} sources={live.sources} totals={live.totals} {change} /></main>
{:else if live && place.tab === 'activite'}
  <main class="page"><Activity {live} /></main>
{:else if live}
  <main class={['split', { opened: place.id !== null && shown?.id === place.id }]}>
    <div class="list"><SeriesList series={live.series} shown={shown?.id ?? null} {change} /></div>
    <div class="detail">
      {#if shown}{#key shown.id}<div class="inner"><SeriesDetail s={shown} now={live.now} {change} /></div>{/key}{/if}
    </div>
  </main>
{:else if view.status}
  <main class="page">
    {#if view.status.ready}
      <h2>Suwayomi ne répond pas</h2>
      <p class="soft">Les séries reviendront ici dès qu'il aura redémarré.</p>
    {:else}
      <h2>Démarrage en cours</h2>
      <p class="soft">Le premier relevé prend jusqu'à une minute.</p>
    {/if}
  </main>
{/if}
