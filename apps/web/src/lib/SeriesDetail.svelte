<script lang="ts">
  import { tick, untrack } from 'svelte'
  import { bound, inRange, KINDS, kinds, label, ordered, plural, runs, spans, type Kind } from './chapters'
  import { moment } from './format'
  import Switch from './Switch.svelte'
  import type { Chapter, Detail, Rule, Series } from './types'

  let {
    s,
    now,
    change,
  }: { s: Series; now: number; change: (path: string, body: unknown) => Promise<boolean> } = $props()

  const id = $derived(s.id) // not `s`, which is new after every refresh
  let detail = $state.raw<Detail | null>(null)
  let unreadable = $state(false)
  // What is being typed; a refresh never touches it.
  let draft = $state<{ all: boolean; from: string; to: string } | null>(null)
  let open = $state<Kind | null>(null)
  let picked = $state.raw(new Set<number>())
  // The chapters named by the open confirmation: only these are ever sent.
  let asking = $state.raw<number[] | null>(null)
  let moved = $state(false)
  let heading = $state<HTMLElement>()
  let first = $state('')
  let last = $state('')
  let badSpan = $state(false)
  let asked = 0

  async function load() {
    const turn = ++asked
    try {
      const reply = await fetch(`/api/series/${id}`, { signal: AbortSignal.timeout(15000) })
      if (!reply.ok) throw new Error()
      const read: Detail = await reply.json()
      if (turn !== asked) return
      detail = { ...read, chapters: ordered(read.chapters) }
      unreadable = false
    } catch {
      if (turn === asked) unreadable = true
    }
  }

  // Read again when the page refresh says something moved.
  const version = $derived([s.downloaded, s.total, s.remaining, s.enabled, s.from, s.to, s.new].join())
  $effect(() => {
    void version
    untrack(load)
  })

  const from = $derived(draft?.all ? null : bound(draft?.from ?? ''))
  const to = $derived(draft?.all ? null : bound(draft?.to ?? ''))
  const problem = $derived.by(() => {
    if (!draft) return ''
    if (from === undefined || to === undefined) return 'Écris un numéro de chapitre, par exemple 12 ou 12,5.'
    return from !== null && to !== null && from > to ? 'La fin de la plage est avant son début.' : ''
  })
  const typed = $derived<Rule | null>(
    draft && detail && !problem ? { ...detail.rule, from: from ?? null, to: to ?? null } : null,
  )
  const dirty = $derived(
    !!draft && (!!problem || (!!typed && (typed.from !== detail?.rule.from || typed.to !== detail?.rule.to))),
  )
  const rule = $derived(typed ?? detail?.rule)
  const all = $derived(draft ? draft.all : detail?.rule.from === null && detail?.rule.to === null)

  const chapters = $derived(detail?.chapters ?? [])
  const where = $derived(kinds(chapters, dirty && typed ? typed : undefined))
  const bits = $derived(runs(where))
  const groups = $derived(
    (Object.keys(KINDS) as Kind[])
      .map((kind) => ({ kind, list: chapters.filter((_, i) => where[i] === kind) }))
      .filter((g) => g.list.length),
  )
  const size = (kind: Kind) => groups.find((g) => g.kind === kind)?.list.length ?? 0

  const brace = $derived.by(() => {
    if (!rule || !chapters.length) return null
    const inside = chapters.map((c) => inRange(rule, c.number))
    const [a, b] = [inside.indexOf(true), inside.lastIndexOf(true)]
    return a < 0 ? null : { left: (100 * a) / chapters.length, width: (100 * (b - a + 1)) / chapters.length }
  })

  // A chapter that can no longer be deleted leaves the selection.
  const chosen = $derived(chapters.filter((c, i) => where[i] === 'out' && picked.has(c.id)))

  // If one of them moved meanwhile, the question is no longer the one that was read.
  $effect(() => {
    if (!asking) return
    const out = new Set(chapters.filter((_, i) => where[i] === 'out').map((c) => c.id))
    if (asking.every((chapter) => out.has(chapter))) return
    asking = null
    moved = true
  })
  $effect(() => {
    if (!s.enabled) draft = null
  })

  function ask(list: Chapter[]) {
    asking = (chosen.length ? chosen : list).map((c) => c.id)
    moved = false
  }

  async function dismiss() {
    asking = null
    await tick()
    heading?.focus() // the button that had it is gone
  }

  const shown = (n: number | null | undefined) => (n == null ? '' : String(n).replace('.', ','))

  function everything() {
    draft = { all: true, from: '', to: '' }
    asking = null
  }

  function range() {
    asking = null
    const start = detail?.rule.from ?? chapters.find((c) => c.number >= 0)?.number
    draft = { all: false, from: shown(start), to: shown(detail?.rule.to) }
  }

  function type(event: Event & { currentTarget: HTMLInputElement }) {
    const { name, value } = event.currentTarget
    draft = { all: false, from: shown(detail?.rule.from), to: shown(detail?.rule.to), ...draft, [name]: value }
    asking = null
  }

  async function save(changes: Partial<Rule>) {
    const done = await change(`/api/series/${id}`, changes)
    if (done) await load()
    return done
  }

  async function apply(event: SubmitEvent) {
    event.preventDefault()
    if (typed && dirty && (await save({ from: typed.from, to: typed.to }))) draft = null
  }

  function toggle(kind: Kind) {
    open = open === kind ? null : kind
    picked = new Set()
    asking = null
    moved = false
    badSpan = false
  }

  function pick(c: Chapter) {
    const next = new Set(picked)
    if (!next.delete(c.id)) next.add(c.id)
    picked = next
    asking = null
    moved = false
  }

  function pickSpan(event: SubmitEvent, list: Chapter[]) {
    event.preventDefault()
    const [a, b] = [bound(first), bound(last)]
    badSpan = a === undefined || b === undefined || (a === null && b === null) || (a !== null && b !== null && a > b)
    if (badSpan || a === undefined || b === undefined) return
    const span = list.filter((c) => c.number >= (a ?? 0) && (b === null || c.number <= b))
    picked = new Set([...picked, ...span.map((c) => c.id)])
    first = last = ''
    asking = null
  }

  async function remove() {
    if (!asking) return
    const chapters = asking
    await dismiss()
    if (await change(`/api/series/${id}/delete`, { chapters })) picked = new Set()
    await load()
  }
</script>

<a class="back" href="#series">‹ Séries</a>
<div class="head">
  <img src="/api/cover/{s.id}" alt="" />
  <div>
    <h1>{s.title}</h1>
    <p class="soft">
      {plural(s.downloaded, 'chapitre')} sur {s.total}{#if s.enabled && s.days_left !== null}, encore {s.remaining} à prendre
        (environ {plural(Math.max(1, Math.round(s.days_left)), 'jour')}){/if}
    </p>
    <p class="soft">Source : {s.source}</p>
    {#if s.held_until !== null && (s.remaining || !s.total)}
      <p class="warn">
        En pause, reprise {moment(s.held_until, now)}.{#if s.cause}<br />{s.cause.chapter} : {s.cause.reason}{/if}
      </p>
    {/if}
  </div>
</div>

{#if unreadable}
  <p class="notice" role="alert">Les chapitres de cette série sont illisibles. <button type="button" onclick={load}>Réessayer</button></p>
{/if}

{#if detail}
  {#if chapters.length}
    <div class="stalk" aria-hidden="true">
      {#if brace}<span class="brace" style="left:{brace.left}%;width:{brace.width}%"></span>{/if}
      <div class={['bits', { tight: bits.length > 40 }]}>
        {#each bits as bit, i (i)}<i class={bit.kind} style="flex:{bit.count}" title={KINDS[bit.kind]}></i>{/each}
      </div>
      <div class="ends"><span>{label(chapters[0])}</span><span>{label(chapters[chapters.length - 1])}</span></div>
    </div>
  {/if}

  <section class="setting">
    <div class="line">
      <div>
        <h2>Télécharger cette série</h2>
        <p class="soft">
          {#if detail.rule.enabled}Couper n'efface rien.{:else if size('gone')}Réactiver reprendra les chapitres supprimés qui sont
            dans la plage.{:else if detail.rule.new}Coupée : seuls les nouveaux chapitres arrivent encore.{:else}Coupée : plus rien n'arrive.{/if}
        </p>
      </div>
      <Switch on={detail.rule.enabled} label="Télécharger cette série" change={(enabled) => save({ enabled })} />
    </div>
    {#if detail.rule.enabled}
      <form onsubmit={apply}>
        <div class="range">
          <div class="segments">
            <button type="button" aria-pressed={all} onclick={everything}>Tous</button>
            <button type="button" aria-pressed={!all} onclick={() => all && range()}>Une plage</button>
          </div>
          {#if !all}
            <div class="bounds">
              <label>du <input name="from" inputmode="decimal" autocomplete="off" placeholder="début" value={draft?.from ?? shown(detail.rule.from)} oninput={type} /></label>
              <label>au <input name="to" inputmode="decimal" autocomplete="off" placeholder="fin" value={draft?.to ?? shown(detail.rule.to)} oninput={type} /></label>
            </div>
          {/if}
        </div>
        <div aria-live="polite">{#if dirty}
          <div class="ask">
            <p>
              {#if problem}{problem}{:else}
                {size('wait') ? `${plural(size('wait'), 'chapitre')} à télécharger.` : 'Rien de plus à télécharger.'}
                {#if size('out')}{plural(size('out'), 'chapitre')} hors plage : gardés, mais supprimables.{/if}
              {/if}
            </p>
            <button type="button" class="quiet" onclick={() => (draft = null)}>Annuler</button>
            <button class="main" disabled={!!problem}>Appliquer</button>
          </div>
        {/if}</div>
      </form>
    {/if}
  </section>

  <section class="setting line">
    <div>
      <h2>Prendre les nouveaux chapitres</h2>
      <p class="soft">Dès leur sortie, même hors plage.</p>
    </div>
    <Switch on={detail.rule.new} label="Prendre les nouveaux chapitres" change={(fresh) => save({ new: fresh })} />
  </section>

  <section class="setting">
    <h2 tabindex="-1" bind:this={heading}>Chapitres</h2>
    {#if moved}<p class="warn" role="alert">La liste a changé pendant la confirmation. Rien n'a été supprimé.</p>{/if}
    {#each groups as g (g.kind)}
      <div class="group">
        <div class="line">
          <button type="button" class="who" aria-expanded={open === g.kind} onclick={() => toggle(g.kind)}>
            <i class="key {g.kind}"></i>
            <span class="grow">
              <b>{KINDS[g.kind]}</b> <span class="soft">{g.list.length}</span>
              <span class="soft where">{spans(chapters, new Set(g.list.map((c) => c.id)))}</span>
            </span>
            <span class="chevron" aria-hidden="true">›</span>
          </button>
          {#if g.kind === 'out' && !dirty}
            <button type="button" class="danger" onclick={() => ask(g.list)}>
              {chosen.length ? `Supprimer ${chosen.length}` : 'Tout supprimer'}
            </button>
          {/if}
        </div>
        {#if g.kind === 'out' && asking && !dirty}
          <div class="ask bad">
            <p role="alert">
              <b>Supprimer {plural(asking.length, 'chapitre')} du serveur ?</b><br />
              Ils disparaissent pour tous les comptes. Les copies sur les téléphones restent.
            </p>
            <button type="button" class="quiet" onclick={dismiss}>Garder</button>
            <button type="button" class="danger sure" onclick={remove}>Supprimer</button>
          </div>
        {/if}
        {#if open === g.kind}
          {#if g.kind === 'out' && !dirty && g.list.length > 20}
            <form class="bounds" onsubmit={(event) => pickSpan(event, g.list)}>
              <label>Choisir du <input inputmode="decimal" autocomplete="off" bind:value={first} /></label>
              <label>au <input inputmode="decimal" autocomplete="off" bind:value={last} /></label>
              <button class="quiet">Ajouter</button>
              {#if chosen.length}<button type="button" class="quiet" onclick={() => (picked = new Set())}>Tout décocher</button>{/if}
              {#if badSpan}<p class="bad" role="alert">Écris deux numéros, du plus petit au plus grand.</p>{/if}
            </form>
          {/if}
          <div class="numbers">
            {#each g.list as c (c.id)}
              {#if g.kind === 'out' && !dirty}
                <button type="button" class={{ wide: c.number < 0 }} title={c.name} aria-pressed={picked.has(c.id)} onclick={() => pick(c)}>{label(c)}</button>
              {:else}
                <span class={{ wide: c.number < 0 }} title={c.name}>{label(c)}</span>
              {/if}
            {/each}
          </div>
        {/if}
      </div>
    {:else}
      <p class="soft">Aucun chapitre connu pour le moment.</p>
    {/each}
  </section>
{/if}
