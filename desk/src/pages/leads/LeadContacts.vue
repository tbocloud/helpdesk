<template>
  <section
    class="rounded-xl border border-outline-gray-2 bg-surface-base p-4"
    :aria-labelledby="titleId"
  >
    <h2 :id="titleId" class="mb-2 text-base font-semibold text-ink-gray-9">
      {{ __("Contacts") }}
    </h2>
    <ul role="list" class="flex flex-col">
      <li
        v-for="(contact, i) in contacts"
        :key="`${contact.name}-${contact.added_on || i}`"
        class="flex gap-3 border-b border-outline-gray-1 py-3 first:pt-1 last:border-b-0 last:pb-0"
      >
        <PersonAvatar :name="contact.name" size="md" />
        <div class="flex min-w-0 flex-1 flex-col gap-1">
          <p class="text-base-medium text-ink-gray-9 break-words">
            {{ contact.name }}
          </p>
          <dl
            class="grid grid-cols-[4.5rem_minmax(0,1fr)] gap-x-3 gap-y-1 text-sm"
          >
            <template v-if="contact.number">
              <dt class="text-ink-gray-6">{{ __("Number") }}</dt>
              <dd class="min-w-0 break-words">
                <a
                  :href="`tel:${contact.number}`"
                  class="rounded font-mono tabular-nums text-ink-gray-8 underline decoration-outline-gray-3 underline-offset-2 hover:text-ink-gray-9 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                  >{{ contact.number }}</a
                >
              </dd>
            </template>
            <template v-if="contact.email">
              <dt class="text-ink-gray-6">{{ __("Email") }}</dt>
              <dd class="min-w-0 break-words">
                <a
                  :href="`mailto:${contact.email}`"
                  class="rounded font-mono text-ink-gray-8 underline decoration-outline-gray-3 underline-offset-2 hover:text-ink-gray-9 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                  >{{ contact.email }}</a
                >
              </dd>
            </template>
            <template v-if="contact.company">
              <dt class="text-ink-gray-6">{{ __("Company") }}</dt>
              <dd class="min-w-0 break-words text-ink-gray-8">
                {{ contact.company }}
              </dd>
            </template>
            <template v-if="contact.remarks">
              <dt class="text-ink-gray-6">{{ __("Remarks") }}</dt>
              <dd
                class="min-w-0 whitespace-pre-line break-words text-ink-gray-8"
              >
                {{ contact.remarks }}
              </dd>
            </template>
          </dl>
          <p
            v-if="contact.added_by || contact.added_on"
            class="text-xs text-ink-gray-6"
          >
            <template v-if="contact.added_by">{{
              __("Added by {0}", [contact.added_by])
            }}</template>
            <template v-if="contact.added_by && contact.added_on"> · </template>
            <time
              v-if="contact.added_on"
              :datetime="contact.added_on"
              :title="dayjs(contact.added_on).format('D MMM YYYY, h:mm a')"
              >{{ dayjs(contact.added_on).fromNow() }}</time
            >
          </p>
        </div>
      </li>
    </ul>
  </section>
</template>

<script setup lang="ts">
import { dayjs } from "frappe-ui";
import { useId } from "vue";
import PersonAvatar from "@/components/PersonAvatar.vue";
import type { LeadContact } from "./leads";

defineProps<{ contacts: LeadContact[] }>();

const titleId = useId();
</script>
