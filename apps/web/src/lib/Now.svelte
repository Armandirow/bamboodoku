<script lang="ts">
  import { stateLine } from './format'
  import type { Live } from './types'

  let { live }: { live: Live } = $props()

  const item = $derived(live.current[0] ?? live.forced.find((i) => !i.failed))
  const line = $derived(stateLine(live.state, live.now))
  const percent = $derived(Math.floor((item?.progress ?? 0) * 100))
  const following = $derived(live.upcoming[0])
</script>

<div class="now">
  {#if item && line.colour !== 'bad'}
    <img src="/api/cover/{item.manga}" alt="" />
    <div class="grow">
      <div class="line"><b>{item.title}</b><span class="soft">{item.chapter}</span><span>{percent} %</span></div>
      <div class="bar"><i style="width:{percent}%"></i></div>
    </div>
  {:else}
    <i class="dot" style="background:var(--{line.colour})"></i>
    <div class="grow">{line.text}</div>
  {/if}
  <div class="today">
    <div><b>{live.totals.today_ok}</b> aujourd'hui</div>
    {#if following}<div class="cut">puis {following.title}</div>{/if}
  </div>
</div>
