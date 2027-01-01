<script lang="ts">
  import { stateLine } from './format'
  import type { Live } from './types'

  let { live }: { live: Live } = $props()

  // one per source: they download next to each other
  const items = $derived([...live.current, ...live.forced].filter((i) => !i.failed).slice(0, 4))
  const line = $derived(stateLine(live.state, live.now))
  const following = $derived(live.upcoming[0])
</script>

<div class="now">
  {#if items.length && line.colour !== 'bad'}
    <div class="grow items">
      {#each items as item, i (i)}
        {const percent = $derived(Math.floor(item.progress * 100))}
        <div class="item">
          <img src="/api/cover/{item.manga}" alt="" />
          <div class="grow">
            <div class="line"><b>{item.title}</b><span class="soft">{item.chapter}</span><span>{percent} %</span></div>
            <div class="bar"><i style="width:{percent}%"></i></div>
          </div>
        </div>
      {/each}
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
