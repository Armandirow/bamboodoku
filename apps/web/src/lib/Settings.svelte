<script lang="ts">
  import { untrack } from 'svelte'
  import { size } from './format'
  import type { Settings, Totals } from './types'

  let {
    settings,
    totals,
    change,
  }: {
    settings: Settings
    totals: Totals | null
    change: (path: string, body: unknown) => Promise<boolean>
  } = $props()

  const PACE: [keyof Settings, string][] = [
    ['daily_cap', 'Chapitres par jour, au maximum'],
    ['delay', 'Secondes entre deux chapitres'],
    ['min_delay', 'Secondes au plus rapide, après des journées sans échec'],
  ]

  // Copied once, so a refresh never overwrites what is being typed.
  const initial = untrack(() => settings)
  let saved = $state(false)

  async function save(event: SubmitEvent) {
    event.preventDefault()
    const form = new FormData(event.currentTarget as HTMLFormElement)
    const values = Object.fromEntries([...form].map(([name, value]) => [name, Number(value)]))
    saved = await change('/api/settings', values)
  }
</script>

{#snippet field(name: keyof Settings, text: string)}
  <label class="field">
    <span>{text}</span>
    <input type="number" required {name} value={initial[name].value} min={initial[name].min} max={initial[name].max} />
  </label>
{/snippet}

<form onsubmit={save} oninput={() => (saved = false)}>
  <section>
    <h2>Rythme</h2>
    {#each PACE as [name, text] (name)}{@render field(name, text)}{/each}
    <p class="soft">
      Le délai raccourcit d'un cran après chaque journée sans échec et remonte après un échec. Trop vite, la source peut
      bloquer le serveur.
    </p>
  </section>
  <section>
    <h2>Disque</h2>
    {@render field('min_free_gb', "S'arrêter quand il reste moins de (Go)")}
    {#if totals}
      <p class="soft">{size(totals.used)} de chapitres, {size(totals.free)} libres sur {size(totals.disk)}.</p>
    {/if}
  </section>
  <div class="line start">
    <button class="main">Enregistrer</button>
    <span role="status">{saved ? '✓ Enregistré' : ''}</span>
  </div>
</form>
