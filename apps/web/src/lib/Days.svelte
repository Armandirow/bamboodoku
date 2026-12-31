<script lang="ts">
  import type { Day } from './types'

  let { days }: { days: Day[] } = $props()

  const top = $derived(Math.max(1, ...days.map((d) => d.ok)))
</script>

<div class="card days">
  {#each days as d (d.date)}
    <div title="{d.date} : {d.ok} téléchargés, {d.failed} échecs">
      <div class="col">
        <small>{d.ok}</small>
        <span style="height:{Math.floor((d.ok * 80) / top)}%"></span>
      </div>
      <div class="base">
        <small>{d.date.slice(8)}/{d.date.slice(5, 7)}{#if d.failed}<br /><span class="bad">✕ {d.failed}</span>{/if}</small>
      </div>
    </div>
  {/each}
</div>
