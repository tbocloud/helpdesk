<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
      {{ __("2. Client-wise monthly performance") }}
    </h2>

    <p
      v-if="!clients.length"
      class="rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-14 text-center text-p-sm text-ink-gray-6"
    >
      {{
        customer
          ? __("{0} had no posts, tasks, boosts or leads this month.", customer)
          : __(
              "No client had posts, tasks, boosts or leads this month. Pick another month above."
            )
      }}
    </p>

    <template v-else>
      <!-- every client on one table to scan; the cards below hold the rest -->
      <div
        class="overflow-x-auto rounded-xl border border-outline-gray-2 bg-surface-base"
      >
        <table class="w-full min-w-[900px] text-left text-sm">
          <thead
            class="border-b border-outline-gray-2 bg-surface-gray-1 text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
          >
            <tr>
              <th scope="col" class="h-11 px-3 pl-4">{{ __("Client") }}</th>
              <th
                v-for="col in SUMMARY_COLUMNS"
                :key="col"
                scope="col"
                class="h-11 px-3 text-right last:pr-4"
              >
                {{ col }}
              </th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="client in clients"
              :key="client.customer"
              class="border-b border-outline-gray-1 last:border-0"
            >
              <th scope="row" class="px-3 py-2.5 pl-4 font-medium">
                <button
                  type="button"
                  class="rounded text-left text-ink-gray-9 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                  @click="openClient(client.customer)"
                >
                  {{ client.customer }}
                </button>
              </th>
              <td class="px-3 text-right tabular-nums">
                {{ client.published }} / {{ client.planned_total }}
              </td>
              <td class="px-3 text-right tabular-nums">
                {{ client.target ?? "—" }}
              </td>
              <td
                class="px-3 text-right tabular-nums"
                :class="onTimeClass(client.on_time_pct)"
              >
                {{ pctText(client.on_time_pct) }}
              </td>
              <td class="px-3 text-right tabular-nums">
                {{ pctText(client.approval.rate) }}
              </td>
              <td class="px-3 text-right tabular-nums">
                {{ client.social ? countText(client.social.reach) : "—" }}
              </td>
              <td class="px-3 text-right tabular-nums">
                {{ countText(client.leads) }}
              </td>
              <td class="px-3 text-right tabular-nums">
                {{ moneyText(client.ad_spend) }}
              </td>
              <td
                class="px-3 text-right tabular-nums"
                :class="client.pending.missed ? 'text-danger' : ''"
              >
                {{ client.pending.posts }}
              </td>
              <td
                class="px-3 pr-4 text-right font-medium tabular-nums"
                :class="
                  client.score == null
                    ? 'text-ink-gray-5'
                    : INK[scoreTone(client.score)]
                "
              >
                {{ client.score ?? "—" }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <details
        v-for="(client, index) in clients"
        :id="cardId(client.customer)"
        :key="client.customer"
        class="group rounded-xl border border-outline-gray-2 bg-surface-base"
        :open="index === 0 || opened.has(client.customer)"
      >
        <summary
          class="flex cursor-pointer list-none flex-wrap items-center gap-x-4 gap-y-1 rounded-xl p-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
        >
          <LucideChevronRight
            class="size-4 shrink-0 text-ink-gray-5 transition-transform group-open:rotate-90"
            aria-hidden="true"
          />
          <h3 class="text-base font-semibold text-ink-gray-9">
            {{ client.customer }}
          </h3>
          <span class="text-sm text-ink-gray-6">
            {{
              __(
                "{0} of {1} posts published",
                String(client.published),
                String(client.planned_total)
              )
            }}
            ·
            {{ __("account score {0}", String(client.score ?? "—")) }}
          </span>
        </summary>

        <div
          class="grid grid-cols-1 gap-4 border-t border-outline-gray-2 p-4 lg:grid-cols-2"
        >
          <!-- social accounts -->
          <div class="flex flex-col gap-3">
            <h4 class="text-sm font-semibold text-ink-gray-8">
              {{ __("Social media") }}
            </h4>
            <p
              v-if="!client.social"
              class="rounded-lg bg-surface-gray-1 px-3 py-2.5 text-p-sm text-ink-gray-6"
            >
              {{
                __(
                  "No Meta account is connected for this client. Connect it from the client's project, on its Meta tab."
                )
              }}
            </p>
            <p
              v-else-if="!insightsEnabled || !client.social.synced"
              class="rounded-lg bg-surface-gray-1 px-3 py-2.5 text-p-sm text-ink-gray-6"
            >
              {{
                insightsEnabled
                  ? __(
                      "Meta hasn't sent numbers for this client yet. The Client report's Sync now reads them."
                    )
                  : __(
                      "Reach reports are switched off (Settings → Meta), so there are no social numbers."
                    )
              }}
            </p>
            <table class="w-full text-sm">
              <thead class="text-xs text-ink-gray-6">
                <tr>
                  <th scope="col" class="py-1 text-left font-medium">
                    {{ __("Platform") }}
                  </th>
                  <th scope="col" class="py-1 text-right font-medium">
                    {{ __("Opening") }}
                  </th>
                  <th scope="col" class="py-1 text-right font-medium">
                    {{ __("Closing") }}
                  </th>
                  <th scope="col" class="py-1 text-right font-medium">
                    {{ __("Growth") }}
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="platform in PLATFORMS"
                  :key="platform.key"
                  class="border-t border-outline-gray-1"
                >
                  <th scope="row" class="py-2 text-left font-normal">
                    {{ platform.label }}
                    <span class="text-ink-gray-5">{{ platform.unit }}</span>
                  </th>
                  <template v-if="platform.key === 'YouTube'">
                    <td
                      colspan="3"
                      class="py-2 text-right text-xs text-ink-gray-5"
                    >
                      {{ __("N/A") }} · {{ unavailable.youtube }}
                    </td>
                  </template>
                  <template v-else>
                    <td class="py-2 text-right tabular-nums">
                      {{ countText(followers(client, platform.key)?.opening) }}
                    </td>
                    <td class="py-2 text-right tabular-nums">
                      {{ countText(followers(client, platform.key)?.closing) }}
                    </td>
                    <td class="py-2 text-right font-medium tabular-nums">
                      {{ growthText(followers(client, platform.key)?.growth) }}
                    </td>
                  </template>
                </tr>
              </tbody>
            </table>
            <dl
              v-if="client.social"
              class="grid grid-cols-2 gap-x-4 gap-y-2 sm:grid-cols-3"
            >
              <div v-for="fig in socialFigures(client)" :key="fig.label">
                <dt class="text-xs text-ink-gray-6">{{ fig.label }}</dt>
                <dd
                  class="font-mono text-base font-semibold tabular-nums text-ink-gray-9"
                >
                  {{ fig.value }}
                </dd>
                <dd v-if="fig.note" class="text-[11px] text-ink-gray-5">
                  {{ fig.note }}
                </dd>
              </div>
            </dl>
          </div>

          <!-- what the calendar delivered -->
          <div class="flex flex-col gap-3">
            <h4 class="text-sm font-semibold text-ink-gray-8">
              {{ __("Deliverables") }}
            </h4>
            <div class="flex flex-col gap-2.5">
              <div
                v-for="row in deliveryRows(client)"
                :key="row.label"
                class="flex flex-col gap-1"
              >
                <span class="flex justify-between gap-2 text-sm">
                  <span class="text-ink-gray-7">{{ row.label }}</span>
                  <span class="tabular-nums text-ink-gray-9">
                    {{ row.done }} / {{ row.of ?? "—" }}
                  </span>
                </span>
                <span
                  class="block h-1.5 overflow-hidden rounded-full bg-surface-gray-2"
                  aria-hidden="true"
                >
                  <span
                    class="block h-full rounded-full bg-success"
                    :style="{
                      width: `${
                        row.of ? Math.min((row.done * 100) / row.of, 100) : 0
                      }%`,
                    }"
                  />
                </span>
              </div>
            </div>
            <dl class="grid grid-cols-2 gap-x-4 gap-y-2 sm:grid-cols-3">
              <div v-for="fig in accountFigures(client)" :key="fig.label">
                <dt class="text-xs text-ink-gray-6">{{ fig.label }}</dt>
                <dd
                  class="font-mono text-base font-semibold tabular-nums"
                  :class="fig.tone ? INK[fig.tone] : 'text-ink-gray-9'"
                >
                  {{ fig.value }}
                </dd>
                <dd v-if="fig.note" class="text-[11px] text-ink-gray-5">
                  {{ fig.note }}
                </dd>
              </div>
            </dl>
          </div>

          <!-- the lists behind this client's numbers, in the side panel -->
          <div class="flex flex-wrap gap-2 lg:col-span-2">
            <Button
              v-for="link in drillLinks(client)"
              :key="link.title"
              :label="link.label"
              aria-haspopup="dialog"
              @click="emit('drill', link)"
            >
              <template #prefix>
                <component :is="link.icon" class="size-4" aria-hidden="true" />
              </template>
            </Button>
          </div>

          <!-- campaigns -->
          <div class="flex flex-col gap-2 lg:col-span-2">
            <h4 class="text-sm font-semibold text-ink-gray-8">
              {{ __("Campaigns") }}
            </h4>
            <p
              v-if="!client.campaigns.length"
              class="text-p-sm text-ink-gray-6"
            >
              {{ __("No campaign named on this client's posts this month.") }}
            </p>
            <div v-else class="overflow-x-auto">
              <table class="w-full min-w-[520px] text-sm">
                <thead class="text-xs text-ink-gray-6">
                  <tr>
                    <th scope="col" class="py-1 text-left font-medium">
                      {{ __("Campaign") }}
                    </th>
                    <th scope="col" class="py-1 text-right font-medium">
                      {{ __("Posts planned") }}
                    </th>
                    <th scope="col" class="py-1 text-right font-medium">
                      {{ __("Published") }}
                    </th>
                    <th scope="col" class="py-1 text-right font-medium">
                      {{ __("On time") }}
                    </th>
                    <th scope="col" class="py-1 text-right font-medium">
                      {{ __("Ad spend") }}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  <tr
                    v-for="c in client.campaigns"
                    :key="c.campaign"
                    class="border-t border-outline-gray-1"
                  >
                    <th
                      scope="row"
                      class="max-w-xs truncate py-2 text-left font-normal"
                      :title="c.campaign"
                    >
                      <button
                        type="button"
                        aria-haspopup="dialog"
                        class="max-w-full truncate rounded text-left text-ink-gray-9 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                        @click="
                          emit('drill', {
                            what: 'posts',
                            customer: client.customer,
                            campaign: c.campaign,
                            title: c.campaign,
                          })
                        "
                      >
                        {{ c.campaign }}
                      </button>
                    </th>
                    <td class="py-2 text-right tabular-nums">
                      {{ c.planned }}
                    </td>
                    <td class="py-2 text-right tabular-nums">
                      {{ c.published }}
                    </td>
                    <td
                      class="py-2 text-right tabular-nums"
                      :class="onTimeClass(c.on_time_pct)"
                    >
                      {{ pctText(c.on_time_pct) }}
                    </td>
                    <td class="py-2 text-right tabular-nums">
                      {{ moneyText(c.ad_spend) }}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </details>
    </template>
  </section>
</template>

<script setup lang="ts">
import { INK, type Tone } from "@/components/tone";
import { __ } from "@/translation";
import { Button } from "frappe-ui";
import { nextTick, reactive, useId } from "vue";
import LucideChevronRight from "~icons/lucide/chevron-right";
import LucideClipboardList from "~icons/lucide/clipboard-list";
import LucideImage from "~icons/lucide/image";
import LucideWallet from "~icons/lucide/wallet";
import {
  onTimeClass,
  pctText,
  scoreTone,
} from "../../../performance/performanceMeta";
import {
  countText,
  growthText,
  KIND_LABELS,
  KINDS,
  moneyText,
  type ClientRow,
  type DmReport,
  type DrillSpec,
  type Followers,
} from "../../dmReport";

const props = defineProps<{
  clients: ClientRow[];
  unavailable: DmReport["unavailable"];
  insightsEnabled: boolean;
  /** the client picked on the page, if any */
  customer?: string;
}>();
const emit = defineEmits<{ drill: [spec: DrillSpec] }>();

function drillLinks(client: ClientRow) {
  const customer = client.customer;
  return [
    {
      what: "posts",
      customer,
      label: __("Posts ({0})", String(client.planned_total)),
      title: __("Posts"),
      icon: LucideImage,
    },
    {
      what: "tasks",
      customer,
      label: __("Tasks"),
      title: __("Tasks"),
      icon: LucideClipboardList,
    },
    ...(client.ad_spend.length
      ? [
          {
            what: "boosts",
            customer,
            label: __("Boosts"),
            title: __("Boosts"),
            icon: LucideWallet,
          },
        ]
      : []),
  ] as (DrillSpec & { label: string; icon: unknown })[];
}

const headingId = useId();

const SUMMARY_COLUMNS = [
  __("Published / planned"),
  __("Monthly target"),
  __("On time"),
  __("Approval rate"),
  __("Reach"),
  __("Leads"),
  __("Ad spend"),
  __("Pending"),
  __("Score"),
];

const PLATFORMS = [
  { key: "Instagram", label: __("Instagram"), unit: __("followers") },
  { key: "Facebook", label: __("Facebook"), unit: __("followers") },
  { key: "YouTube", label: __("YouTube"), unit: __("subscribers") },
] as const;

const opened = reactive(new Set<string>());
const cardId = (customer: string) =>
  `dm-client-${customer.replace(/[^a-zA-Z0-9]+/g, "-")}`;

async function openClient(customer: string) {
  opened.add(customer);
  await nextTick();
  const card = document.getElementById(cardId(customer)) as HTMLDetailsElement;
  if (!card) return;
  card.open = true;
  card.scrollIntoView({ behavior: "smooth", block: "start" });
  card.querySelector("summary")?.focus({ preventScroll: true });
}

function followers(
  client: ClientRow,
  platform: "Instagram" | "Facebook"
): Followers | undefined {
  return client.social?.platforms[platform];
}

function socialFigures(client: ClientRow) {
  const s = client.social!;
  return [
    { label: __("Total reach"), value: countText(s.reach) },
    {
      label: __("Impressions"),
      value: __("N/A"),
      note: props.unavailable.impressions,
    },
    { label: __("Views"), value: countText(s.views) },
    {
      label: __("Engagement rate"),
      value: s.engagement_rate == null ? "—" : `${s.engagement_rate}%`,
    },
    { label: __("Likes"), value: countText(s.likes) },
    { label: __("Comments"), value: countText(s.comments) },
    { label: __("Shares"), value: countText(s.shares) },
    { label: __("Profile visits"), value: countText(s.profile_visits) },
    { label: __("Link clicks"), value: countText(s.link_clicks) },
  ];
}

function deliveryRows(client: ClientRow) {
  return [
    {
      label: __("Monthly target vs achieved"),
      done: client.published,
      of: client.target,
    },
    ...KINDS.map((kind) => ({
      label: __("{0}: planned vs delivered", KIND_LABELS[kind]),
      done: client.kinds[kind].delivered,
      of: client.kinds[kind].planned,
    })),
  ];
}

function accountFigures(
  client: ClientRow
): { label: string; value: string; note?: string; tone?: Tone }[] {
  return [
    { label: __("Leads generated"), value: countText(client.leads) },
    { label: __("Ad spend"), value: moneyText(client.ad_spend) },
    { label: __("Cost per lead"), value: moneyText(client.cost_per_lead) },
    {
      label: __("Client approval rate"),
      value: pctText(client.approval.rate),
      note: client.approval.decided
        ? __(
            "{0} of {1} approved first time",
            String(client.approval.first_time),
            String(client.approval.decided)
          )
        : __("No client decision this month"),
    },
    {
      label: __("Pending deliverables"),
      value: String(client.pending.posts),
      note: __(
        "{0} missed · {1} open tasks",
        String(client.pending.missed),
        String(client.pending.tasks)
      ),
      tone: client.pending.missed ? "danger" : undefined,
    },
    {
      label: __("Account performance score"),
      value: client.score == null ? "—" : `${client.score} / 100`,
      tone: client.score == null ? undefined : scoreTone(client.score),
    },
    {
      label: __("Google Business Profile"),
      value: __("N/A"),
      note: props.unavailable.google_business,
    },
  ];
}
</script>
