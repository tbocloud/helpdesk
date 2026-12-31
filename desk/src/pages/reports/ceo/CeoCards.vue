<template>
  <div
    class="grid grid-cols-1 gap-3 sm:grid-cols-2"
    :class="cards.length % 4 ? 'lg:grid-cols-3' : 'lg:grid-cols-4'"
  >
    <!-- blue when a figure is neither good nor bad: a neutral tile takes its turn
         through the palette, and could come out red -->
    <StatTile
      v-for="card in cards"
      :key="card.key"
      :label="card.label"
      :value="card.value"
      :sub="card.sub || undefined"
      :hint="card.hint"
      :icon="CARD_ICONS[card.key]"
      :icon-tone="card.tone ?? 'info'"
      :delta="card.delta"
      :delta-text="card.delta_text ?? undefined"
      :to="cardLink(card, month)"
    />
  </div>
</template>

<script setup lang="ts">
import StatTile from "@/components/StatTile.vue";
import { CARD_ICONS, cardLink, type CeoCard } from "./ceoReport";

defineProps<{
  cards: CeoCard[];
  /** the month the cards are of, which the records they open are of too */
  month: string;
}>();
</script>
