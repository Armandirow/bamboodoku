<script lang="ts">
  import { size } from './format'
  import type { Totals } from './types'

  let { totals }: { totals: Totals } = $props()

  const tiles = $derived([
    ["Téléchargés aujourd'hui", totals.today_ok, `${totals.total_ok} au total`],
    ["Erreurs aujourd'hui", totals.today_failed, `${totals.week_failed} sur 7 jours · ${totals.total_failed} au total`],
    ['Demandes sur 24 h', totals.sent, `limite ${totals.daily_cap} · rythme actuel ${totals.pace} par jour`],
    ['Place des téléchargements', size(totals.used), `disque de ${size(totals.disk)}`],
    ['Espace libre', size(totals.free), `arrêt sous ${totals.min_free_gb} Go`],
  ])
</script>

<div class="tiles">
  {#each tiles as [label, value, note] (label)}
    <div class="card"><small>{label}</small><b>{value}</b><small>{note}</small></div>
  {/each}
</div>
