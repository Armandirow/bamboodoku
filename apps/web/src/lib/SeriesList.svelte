<script lang="ts">
  import { group, GROUPS, ruleText, type Group } from './chapters'
  import Switch from './Switch.svelte'
  import type { Series } from './types'

  let {
    series,
    shown,
    change,
  }: { series: Series[]; shown: number | null; change: (path: string, body: unknown) => Promise<boolean> } = $props()

  let search = $state('')
  let filter = $state<Group | null>(null)

  const plain = (text: string) => text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase()
  const found = $derived(
    series.filter((s) => (!filter || group(s) === filter) && plain(s.title).includes(plain(search.trim()))),
  )

  function meta(s: Series): string {
    const which = group(s)
    return which === 'Complètes' ? '✓ à jour' : ruleText(s)
  }
</script>

<div class="tools">
  <input type="search" placeholder="Chercher parmi {series.length} séries" aria-label="Chercher une série" bind:value={search} />
  <div class="filters">
    <button type="button" aria-pressed={!filter} onclick={() => (filter = null)}>Toutes {series.length}</button>
    {#each GROUPS as name (name)}
      {const count = $derived(series.filter((s) => group(s) === name).length)}
      {#if count || filter === name}
        <button type="button" aria-pressed={filter === name} onclick={() => (filter = name)}>{name} {count}</button>
      {/if}
    {/each}
  </div>
</div>
<ul class="rows">
  {#each found as s (s.id)}
    <li class={{ on: s.id === shown, off: !s.enabled }}>
      <a href="#serie-{s.id}" aria-current={s.id === shown ? 'true' : undefined}>
        <img src="/api/cover/{s.id}" alt="" loading="lazy" />
        <div class="grow">
          <b class="cut">{s.title}</b>
          <div class="meta cut">
            {s.downloaded} / {s.total} ·
            {#if group(s) === 'En pause'}<span class="warn">pause après un échec</span>{:else}{meta(s)}{/if}
          </div>
          <div class="bar"><i style="width:{s.total ? (100 * s.downloaded) / s.total : 0}%"></i></div>
        </div>
      </a>
      <Switch on={s.enabled} label="Télécharger {s.title}" change={(on) => change(`/api/series/${s.id}`, { enabled: on })} />
    </li>
  {:else}
    <li class="empty">{series.length ? 'Aucune série ne correspond.' : 'Aucune série suivie. Ajoute-en une depuis Suwayomi.'}</li>
  {/each}
</ul>
