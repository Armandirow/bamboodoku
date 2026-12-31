<script lang="ts">
  import { onMount } from 'svelte'
  import Days from './lib/Days.svelte'
  import Errors from './lib/Errors.svelte'
  import { stateLine } from './lib/format'
  import { next, type View } from './lib/poll'
  import Queue from './lib/Queue.svelte'
  import Series from './lib/Series.svelte'
  import Settings from './lib/Settings.svelte'
  import Tiles from './lib/Tiles.svelte'
  import type { Settings as Values, Status } from './lib/types'

  let view = $state.raw<View>({ status: null, offline: false })
  // Kept once received: the form must survive replies that carry no settings.
  let settings = $state.raw<Values | null>(null)

  async function read(): Promise<Status | null> {
    try {
      const reply = await fetch('/api/status', { signal: AbortSignal.timeout(15000) })
      return reply.ok ? await reply.json() : null
    } catch {
      return null
    }
  }

  onMount(() => {
    let timer: number | undefined
    async function refresh() {
      const reply = await read()
      view = next(view, reply)
      if (reply?.ready && reply.suwayomi) settings ??= reply.settings
      timer = window.setTimeout(refresh, 3000)
    }
    refresh()
    return () => window.clearTimeout(timer)
  })
</script>

<h1>Téléchargements</h1>
{#if settings}<Settings {settings} />{/if}
{#if view.offline}<p id="offline">Connexion perdue.</p>{/if}

{#if view.status === null}
  <!-- first read not answered yet -->
{:else if !view.status.ready}
  <p>Démarrage en cours.</p>
{:else if !view.status.suwayomi}
  <p>Suwayomi ne répond pas.</p>
{:else}
  {const live = $derived(view.status)}
  {const line = $derived(stateLine(live.state, live.now))}
  <div><span class="pill"><i style="background:var(--{line.colour})"></i>{line.text}</span></div>
  <Tiles totals={live.totals} />
  <section>
    <h2>En cours</h2>
    {#if live.current.length}
      <Queue items={live.current} big />
    {:else}
      <p class="soft">Rien pour le moment.</p>
    {/if}
  </section>
  {#if live.forced.length}
    <section>
      <h2>Forcés ({live.forced.length})</h2>
      <Queue items={live.forced} />
    </section>
  {/if}
  <section>
    <h2>Ensuite</h2>
    <div class="covers">
      {#each live.upcoming as item (item.manga)}
        <div>
          <img src="/api/cover/{item.manga}" alt="" /><br />
          <b>{item.title}</b><br />
          <span class="soft">{item.chapter}{#if item.more}<br />puis {item.more} autres{/if}</span>
        </div>
      {/each}
    </div>
    {#if !live.upcoming.length}<p class="soft">Rien de prévu pour le moment.</p>{/if}
  </section>
  <section>
    <h2>Séries</h2>
    <Series series={live.series} now={live.now} />
  </section>
  <section>
    <h2>7 derniers jours</h2>
    <Days days={live.days} />
  </section>
  <section>
    <h2>Dernières erreurs</h2>
    <Errors errors={live.errors} />
  </section>
  <p><small>Plan mis à jour il y a {Math.floor(live.now - live.updated)} s</small></p>
{/if}
