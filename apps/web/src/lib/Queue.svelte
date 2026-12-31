<script lang="ts">
  import { keyed } from './format'
  import type { Item } from './types'

  let { items, big = false }: { items: Item[]; big?: boolean } = $props()
</script>

{#each keyed(items, (item) => `${item.manga}/${item.chapter}`) as [key, item] (key)}
  {const done = $derived(Math.floor(item.progress * 100))}
  <div class={['card', 'row', { big }]}>
    <img src="/api/cover/{item.manga}" alt="" />
    <div>
      <b>{item.title}</b><br />{item.chapter}
      <div class="bar"><span style="width:{done}%"></span></div>
      {#if item.failed}<span class="bad">✕ échec</span>{:else}{done} %{/if}
    </div>
  </div>
{/each}
