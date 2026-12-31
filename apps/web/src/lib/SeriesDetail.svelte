<script lang="ts">
  import { onMount } from 'svelte'
  import { chapterLine, deletable, ruleFrom } from './chapters'
  import { saved } from './format'
  import type { Detail } from './types'

  let { id }: { id: number } = $props()

  // read when the card opens and after a change, never by the page refresh
  let detail = $state.raw<Detail | null>(null)
  let scope = $state('all')
  let selected = $state<number[]>([])
  let result = $state('')

  async function load() {
    try {
      const reply = await fetch(`/api/series/${id}`)
      if (!reply.ok) throw new Error()
      detail = await reply.json()
      scope = detail!.rule.from === null && detail!.rule.to === null ? 'all' : 'range'
      selected = []
    } catch {
      result = '✕ Chapitres illisibles'
    }
  }

  async function send(path: string, body: unknown): Promise<number | null> {
    try {
      const reply = await fetch(path, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })
      return reply.status
    } catch {
      return null
    }
  }

  async function save(event: SubmitEvent) {
    event.preventDefault()
    const rule = ruleFrom(new FormData(event.currentTarget as HTMLFormElement))
    const status = await send(`/api/series/${id}`, rule)
    result = saved(status)
    if (status === 200) await load()
  }

  async function remove() {
    if (!confirm(`Supprimer ${selected.length} chapitre(s) du serveur, pour tous les comptes ?`)) return
    const status = await send(`/api/series/${id}/delete`, { chapters: selected })
    result =
      status === 200 ? '✓ Suppression demandée' : status === 409 ? '✕ Chapitre dans la plage' : '✕ Pas supprimé'
    await load()
  }

  onMount(load)
</script>

{#if detail}
  <form class="choices" onsubmit={save}>
    <label><input type="checkbox" name="enabled" checked={detail.rule.enabled} />Télécharger</label>
    <label><input type="radio" name="scope" value="all" bind:group={scope} />tous</label>
    <label>
      <input type="radio" name="scope" value="range" bind:group={scope} />du
      <input type="number" name="from" min="0" step="any" value={detail.rule.from} required={scope === 'range'}
        onfocus={() => (scope = 'range')} />
      au
      <input type="number" name="to" min="0" step="any" value={detail.rule.to} placeholder="la fin"
        onfocus={() => (scope = 'range')} />
    </label>
    <label><input type="checkbox" name="new" checked={detail.rule.new} />Nouveaux chapitres</label>
    <button>Enregistrer</button>
  </form>
  <ul class="chapters">
    {#each detail.chapters as c (c.id)}
      <li>
        <label>
          {#if deletable(c)}
            <input type="checkbox" value={c.id} bind:group={selected} />
          {:else}
            <span class="spacer"></span>
          {/if}
          <b>{c.name}</b> <span class="soft">{chapterLine(c)}</span>
        </label>
      </li>
    {/each}
  </ul>
  <div class="choices">
    <button type="button" onclick={() => (selected = detail!.chapters.filter(deletable).map((c) => c.id))}>
      Tout sélectionner hors plage
    </button>
    <button type="button" disabled={!selected.length} onclick={remove}>
      Supprimer la sélection ({selected.length})
    </button>
  </div>
{/if}
<p role="status">{result}</p>
