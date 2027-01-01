<script lang="ts">
  let { on, label, change }: { on: boolean; label: string; change: (on: boolean) => void } = $props()
</script>

<button type="button" class="switch" role="switch" aria-checked={on} aria-label={label} onclick={() => change(!on)}></button>
