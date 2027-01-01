<script lang="ts">
  import { plural } from './chapters'
  import { clock, day, failures, keyed, stateLine } from './format'
  import type { Live } from './types'

  let { live }: { live: Live } = $props()

  const top = $derived(Math.max(1, ...live.days.map((d) => d.ok)))
</script>

{#if live.forced.length}
  <section>
    <h2>Demandés à la main</h2>
    {#each keyed(live.forced, (i) => `${i.manga}/${i.chapter}`) as [key, item] (key)}
      <div class="entry">
        <img src="/api/cover/{item.manga}" alt="" />
        <div class="grow"><b class="cut">{item.title}</b><div class="soft cut">{item.chapter}</div></div>
        {#if item.failed}<span class="bad">échec</span>{:else}<span>{Math.floor(item.progress * 100)} %</span>{/if}
      </div>
    {/each}
  </section>
{/if}

<section>
  <h2>Sources</h2>
  {#each live.sources as source (source.id)}
    {const line = $derived(stateLine(source.state, live.now))}
    <div class="entry">
      <i class="dot" style="background:var(--{line.colour})"></i>
      <div class="grow">
        <b class="cut">{source.name}</b>
        <div class="soft">{line.text}</div>
      </div>
      <span class="soft numbers-right">{source.sent} sur {source.daily_cap} en 24 h<br />rythme : {source.pace} par jour</span>
    </div>
  {/each}
</section>

<section>
  <h2>À suivre</h2>
  {#each live.upcoming as item (item.manga)}
    <div class="entry">
      <img src="/api/cover/{item.manga}" alt="" />
      <div class="grow">
        <b class="cut">{item.title}</b>
        <div class="soft cut">{item.chapter}{#if item.more}, puis {item.more} de plus{/if}</div>
      </div>
    </div>
  {:else}
    <p class="soft">Rien de prévu pour le moment.</p>
  {/each}
</section>

<section>
  <h2>7 derniers jours</h2>
  <div class="week">
    {#each live.days as d (d.date)}
      <div>
        <span>{d.ok}</span>
        <i style="height:{(90 * d.ok) / top}px"></i>
        <span class="soft">{d.date.slice(8)}/{d.date.slice(5, 7)}</span>
        <span class="bad">{d.failed ? plural(d.failed, 'échec') : ' '}</span>
      </div>
    {/each}
  </div>
  <p class="soft">
    {plural(live.totals.total_ok, 'chapitre')} au total.
  </p>
</section>

<section>
  <h2>Derniers échecs</h2>
  {#each failures(live.errors) as e (`${e.manga}/${e.title}/${e.reason}`)}
    <div class="entry">
      {#if e.manga}<img src="/api/cover/{e.manga}" alt="" />{/if}
      <div class="grow">
        <b class="cut">{e.title}</b>
        <div class="bad">{plural(e.count, 'échec')} : {e.reason}</div>
        <div class="soft cut" title={e.chapters.join(', ')}>{e.chapters.join(', ')}</div>
      </div>
      <span class="soft">{day(e.at)} à {clock(e.at)}</span>
    </div>
  {:else}
    <p class="soft">Aucun échec enregistré.</p>
  {/each}
</section>
