<script lang="ts">
  import { untrack } from 'svelte'
  import { size } from './format'
  import type { Pace, Settings, Source, Totals } from './types'

  let {
    settings,
    sources,
    totals,
    change,
  }: {
    settings: Settings
    sources: Source[]
    totals: Totals | null
    change: (path: string, body: unknown) => Promise<boolean>
  } = $props()

  const PACE: [keyof Pace, string][] = [
    ['daily_cap', 'Chapitres par jour, au maximum'],
    ['delay', 'Secondes entre deux chapitres'],
    ['min_delay', 'Secondes au plus rapide, après des journées sans échec'],
  ]

  // Copied once, so a refresh never overwrites what is being typed.
  const limits = untrack(() => settings)
  const shared = $state<Pace & { min_free_gb: number }>({
    daily_cap: limits.daily_cap.value,
    delay: limits.delay.value,
    min_delay: limits.min_delay.value,
    min_free_gb: limits.min_free_gb.value,
  })
  const each = $state(untrack(() => sources.map(({ id, name, own }) => ({ id, name, own: own && { ...own } }))))
  let saved = $state(false)

  async function save(event: SubmitEvent) {
    event.preventDefault()
    saved = await change('/api/settings', { ...shared, sources: Object.fromEntries(each.map((s) => [s.id, s.own])) })
  }

  function follow(source: (typeof each)[number], own: boolean) {
    const { daily_cap, delay, min_delay } = shared
    source.own = own ? (source.own ?? { daily_cap, delay, min_delay }) : null
    saved = false
  }
</script>

{#snippet field(values: Record<string, number>, name: keyof Settings, text: string)}
  <label class="field">
    <span>{text}</span>
    <input type="number" required bind:value={values[name]} min={limits[name].min} max={limits[name].max} />
  </label>
{/snippet}

<form onsubmit={save} oninput={() => (saved = false)}>
  <section>
    <h2>Rythme commun</h2>
    <p class="soft">Pour chaque source sans rythme à elle. Les sources téléchargent en même temps, chacune avec sa limite.</p>
    {#each PACE as [name, text] (name)}{@render field(shared, name, text)}{/each}
    <p class="soft">
      Le délai raccourcit d'un cran après chaque journée sans échec et remonte après un échec. Trop vite, la source peut
      bloquer le serveur.
    </p>
  </section>
  {#each each as source (source.id)}
    <section>
      <div class="line">
        <h2>{source.name}</h2>
        <div class="segments">
          <button type="button" aria-pressed={!source.own} onclick={() => follow(source, false)}>Rythme commun</button>
          <button type="button" aria-pressed={!!source.own} onclick={() => follow(source, true)}>Son rythme</button>
        </div>
      </div>
      {#if source.own}
        {#each PACE as [name, text] (name)}{@render field(source.own, name, text)}{/each}
      {/if}
    </section>
  {/each}
  <section>
    <h2>Disque</h2>
    {@render field(shared, 'min_free_gb', "S'arrêter quand il reste moins de (Go)")}
    {#if totals}
      <p class="soft">{size(totals.used)} de chapitres, {size(totals.free)} libres sur {size(totals.disk)}.</p>
    {/if}
  </section>
  <div class="line start">
    <button class="main">Enregistrer</button>
    <span role="status">{saved ? '✓ Enregistré' : ''}</span>
  </div>
</form>
