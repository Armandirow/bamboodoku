<script lang="ts">
  import { moment } from './format'
  import SeriesDetail from './SeriesDetail.svelte'
  import type { Series } from './types'

  let { series, now }: { series: Series[]; now: number } = $props()

  // only an opened card asks for its chapters
  let opened = $state<Record<number, boolean>>({})

  function left(s: Series): string {
    if (s.held_until !== null) {
      const cause = s.cause ? `. Cause : ${s.cause.chapter}, ${s.cause.reason}` : ''
      return `en attente après un problème, prochain téléchargement ${moment(s.held_until, now)}${cause}`
    }
    if (s.days_left === null) return s.enabled ? '✓ complet' : 'désactivé'
    return `environ ${s.days_left.toFixed(1)} jours restants`
  }
</script>

{#each series as s (s.id)}
  {const percent = $derived(s.total ? Math.floor((100 * s.downloaded) / s.total) : 0)}
  <div class="card row">
    <img src="/api/cover/{s.id}" alt="" />
    <div>
      <b>{s.title}</b>
      <div class="bar"><span style="width:{percent}%"></span></div>
      {s.downloaded} / {s.total} chapitres · {percent} % ·
      <span class="soft">{left(s)}</span>
      <details ontoggle={(e) => (opened[s.id] = e.currentTarget.open)}>
        <summary>Gérer</summary>
        {#if opened[s.id]}<SeriesDetail id={s.id} />{/if}
      </details>
    </div>
  </div>
{:else}
  <p class="soft">Aucune série suivie.</p>
{/each}
