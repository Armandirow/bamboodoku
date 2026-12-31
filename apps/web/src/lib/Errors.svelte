<script lang="ts">
  import { clock, day, keyed } from './format'
  import type { Failure } from './types'

  let { errors }: { errors: Failure[] } = $props()
</script>

{#each keyed(errors, (e) => `${e.at}/${e.manga}/${e.chapter}`) as [key, e] (key)}
  <div class="card row">
    {#if e.manga}<img src="/api/cover/{e.manga}" alt="" />{/if}
    <div>
      <b>{e.title}</b> · {e.chapter}<br />
      <span class="bad">✕ {e.reason}</span><br />
      <small>{day(e.at)} à {clock(e.at)}</small>
    </div>
  </div>
{:else}
  <p class="soft">✓ Aucune erreur enregistrée.</p>
{/each}
