<template>
  <div class="flex h-full flex-col">
    <LayoutHeader
      :title="__('Messages report')"
      :subtitle="
        __(
          'Per purpose and channel: chats, the AI alone, hand-overs, reply times, leads and the AI\'s drafts.'
        )
      "
    >
      <template #right-header>
        <Button
          size="sm"
          variant="subtle"
          icon-left="lucide-arrow-left"
          :label="__('Messages')"
          @click="router.push({ name: 'Messages' })"
        />
      </template>
    </LayoutHeader>
    <div class="min-h-0 flex-1 overflow-y-auto p-4">
      <div class="mb-4 flex flex-wrap items-end gap-3">
        <label class="flex flex-col gap-1 text-p-sm text-ink-gray-7">
          {{ __("From") }}
          <input
            v-model="fromDate"
            type="date"
            class="rounded border border-outline-gray-2 px-2 py-1.5 text-p-base"
          />
        </label>
        <label class="flex flex-col gap-1 text-p-sm text-ink-gray-7">
          {{ __("To") }}
          <input
            v-model="toDate"
            type="date"
            class="rounded border border-outline-gray-2 px-2 py-1.5 text-p-base"
          />
        </label>
        <Button
          variant="solid"
          :label="__('Show')"
          :loading="loading"
          @click="load"
        />
        <div v-if="report" class="ml-auto text-p-sm text-ink-gray-7">
          {{
            __(
              "WhatsApp replies this month: {0} (Meta's free replies: 1,000)",
              String(report.whatsapp_month)
            )
          }}
        </div>
      </div>
      <div
        v-if="error"
        class="mb-3 rounded-lg bg-surface-red-1 px-3 py-2 text-p-sm text-ink-red-4"
      >
        {{ error }}
      </div>
      <div
        v-if="report && !report.rows.length"
        class="text-p-sm text-ink-gray-5"
      >
        {{ __("No chats in these days.") }}
      </div>
      <div v-else-if="report" class="overflow-x-auto">
        <table class="w-full min-w-[900px] text-left text-p-sm">
          <thead class="text-xs uppercase text-ink-gray-5">
            <tr class="border-b border-outline-gray-2">
              <th class="py-2 pr-3">{{ __("Purpose") }}</th>
              <th class="py-2 pr-3">{{ __("Channel") }}</th>
              <th class="py-2 pr-3 text-right">{{ __("Chats") }}</th>
              <th class="py-2 pr-3 text-right">{{ __("AI alone") }}</th>
              <th class="py-2 pr-3 text-right">{{ __("Handed over") }}</th>
              <th class="py-2 pr-3">{{ __("Why") }}</th>
              <th class="py-2 pr-3 text-right">{{ __("First reply") }}</th>
              <th class="py-2 pr-3 text-right">{{ __("To a person") }}</th>
              <th class="py-2 pr-3 text-right">{{ __("Leads") }}</th>
              <th class="py-2 pr-3 text-right">{{ __("To Support") }}</th>
              <th class="py-2 pr-3 text-right">
                {{ __("AI misread") }}
              </th>
              <th class="py-2 pr-3">{{ __("AI drafts") }}</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="(r, i) in [...report.rows, report.total]"
              :key="i"
              class="border-b border-outline-gray-1"
              :class="{ 'font-semibold': i === report.rows.length }"
            >
              <td class="py-2 pr-3 text-ink-gray-9">{{ r.purpose }}</td>
              <td class="py-2 pr-3 text-ink-gray-7">{{ r.channel }}</td>
              <td class="py-2 pr-3 text-right">{{ r.conversations }}</td>
              <td class="py-2 pr-3 text-right">{{ r.ai_alone }}</td>
              <td class="py-2 pr-3 text-right">{{ r.handed_over }}</td>
              <td class="py-2 pr-3 text-ink-gray-7">
                {{ reasonsText(r.reasons) }}
              </td>
              <td class="py-2 pr-3 text-right">
                {{ minutesText(r.first_reply_minutes) }}
              </td>
              <td class="py-2 pr-3 text-right">
                {{ minutesText(r.to_person_minutes) }}
              </td>
              <td class="py-2 pr-3 text-right">{{ r.leads }}</td>
              <td class="py-2 pr-3 text-right">{{ r.moved_to_support }}</td>
              <td class="py-2 pr-3 text-right">
                {{
                  r.purpose_read
                    ? `${r.purpose_changed} / ${r.purpose_read}`
                    : "—"
                }}
              </td>
              <td class="py-2 pr-3 text-ink-gray-7">
                {{ draftsText(r.drafts) }}
              </td>
            </tr>
          </tbody>
        </table>
        <p class="mt-3 text-p-sm text-ink-gray-6">
          {{
            __(
              "Reply times are medians, in minutes, from the customer's first message. AI misread: chats whose final purpose differs from the AI's reading, sure or unsure, of those the AI read; the bar for Automatic is 90% right on the inbox test set."
            )
          }}
        </p>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, call, dayjs, usePageMeta } from "frappe-ui";
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";

type Row = {
  purpose: string;
  channel: string;
  conversations: number;
  ai_alone: number;
  handed_over: number;
  reasons: Record<string, number>;
  first_reply_minutes: number | null;
  to_person_minutes: number | null;
  leads: number;
  moved_to_support: number;
  purpose_read: number;
  purpose_changed: number;
  drafts: { Accepted: number; Edited: number; "Not used": number };
};
type Report = { rows: Row[]; total: Row; whatsapp_month: number };

const router = useRouter();
const toDate = ref(dayjs().format("YYYY-MM-DD"));
const fromDate = ref(dayjs().subtract(6, "day").format("YYYY-MM-DD"));
const report = ref<Report | null>(null);
const loading = ref(false);
const error = ref("");

async function load() {
  loading.value = true;
  error.value = "";
  try {
    report.value = (await call("helpdesk.api.messages.get_report", {
      from_date: fromDate.value,
      to_date: toDate.value,
    })) as Report;
  } catch (err) {
    error.value = errorText(err, __("Not loaded"));
  } finally {
    loading.value = false;
  }
}

function minutesText(value: number | null) {
  return value == null ? "—" : __("{0} min", String(value));
}

function reasonsText(reasons: Record<string, number>) {
  return (
    Object.entries(reasons || {})
      .map(([why, count]) => `${why} (${count})`)
      .join(", ") || "—"
  );
}

function draftsText(drafts: Row["drafts"]) {
  const made = drafts.Accepted + drafts.Edited + drafts["Not used"];
  if (!made) return "—";
  return __(
    "{0} sent as drafted, {1} edited, {2} not used",
    String(drafts.Accepted),
    String(drafts.Edited),
    String(drafts["Not used"])
  );
}

onMounted(load);
usePageMeta(() => ({ title: __("Messages report") }));
</script>
