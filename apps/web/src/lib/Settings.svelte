<script lang="ts">
  import { untrack } from 'svelte'
  import { saved } from './format'
  import type { Settings } from './types'

  let { settings }: { settings: Settings } = $props()

  const LABELS: Record<keyof Settings, string> = {
    daily_cap: 'Chapitres par jour (maximum)',
    delay: 'Délai entre deux chapitres (secondes)',
    min_delay: 'Délai minimum après accélération (secondes)',
    min_free_gb: "Arrêt si l'espace libre passe sous (Go)",
  }

  // Copied once, so a refresh never overwrites what is being typed.
  const initial = untrack(() => Object.entries(settings) as [keyof Settings, Settings[keyof Settings]][])
  let result = $state('')

  async function save(event: SubmitEvent) {
    event.preventDefault()
    const form = new FormData(event.currentTarget as HTMLFormElement)
    const values = Object.fromEntries([...form].map(([name, value]) => [name, Number(value)]))
    try {
      const reply = await fetch('/api/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(values),
      })
      result = saved(reply.status)
    } catch {
      result = saved(null)
    }
  }
</script>

<details>
  <summary>Réglages</summary>
  <form class="card" onsubmit={save}>
    {#each initial as [name, setting] (name)}
      <div>
        <label for={name}>{LABELS[name]}</label>
        <input type="number" required id={name} {name} value={setting.value} min={setting.min} max={setting.max} />
      </div>
    {/each}
    <button>Enregistrer</button>
    <p role="status">{result}</p>
  </form>
  <small>
    Le délai repart de la valeur choisie, raccourcit d'un cran après chaque journée sans échec jusqu'au minimum, et
    remonte après un échec. Trop vite, la source peut bloquer le serveur.
  </small>
</details>
