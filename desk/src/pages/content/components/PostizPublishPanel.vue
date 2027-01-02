<template>
  <section
    v-if="shown"
    class="flex flex-col gap-4"
    :aria-label="__('Publish to other networks')"
  >
    <h4 class="text-base font-semibold text-ink-gray-9">
      {{ __("LinkedIn, YouTube and more") }}
    </h4>
    <div
      v-if="state.loading && !data"
      class="h-24 animate-pulse rounded-lg bg-surface-gray-1"
      aria-busy="true"
    />
    <p
      v-else-if="state.error && !data"
      role="alert"
      class="flex flex-wrap items-center gap-2 text-p-sm text-danger"
    >
      <LucideCircleAlert class="size-4 shrink-0" aria-hidden="true" />
      {{ errorText(state.error, __("Couldn't load the social channels.")) }}
      <Button
        type="button"
        variant="ghost"
        :label="__('Try again')"
        @click="state.reload()"
      />
    </p>

    <template v-else-if="data">
      <p
        v-if="!data.can_publish"
        class="flex items-start gap-2 text-p-sm text-ink-gray-7"
        role="note"
      >
        <LucideLock class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        {{
          __(
            "Only the project's managers and the Digital Marketing Head can publish."
          )
        }}
      </p>
      <p
        v-else-if="data.blocked_reason"
        class="flex flex-wrap items-start gap-2 text-p-sm text-ink-gray-7"
        role="note"
      >
        <LucideInfo class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        <span class="min-w-0 flex-1">{{ data.blocked_reason }}</span>
        <router-link
          v-if="data.project && !data.channels.length"
          :to="{ name: 'TaskySocial', params: { projectId: data.project } }"
          class="rounded text-sm font-medium text-brand-ink underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
        >
          {{ __("Open the Social tab") }}
        </router-link>
      </p>

      <!-- per-channel results -->
      <ul v-if="data.publishes.length" class="flex flex-col gap-2" role="list">
        <li
          v-for="row in data.publishes"
          :key="row.channel"
          class="flex flex-col gap-1 rounded-lg border border-outline-gray-2 px-3 py-2"
        >
          <div class="flex flex-wrap items-center gap-2">
            <ChannelIcon
              :channel="iconFor(row.target)"
              class="size-4 shrink-0"
            />
            <span class="min-w-0 truncate text-sm-medium text-ink-gray-9">
              {{ channelName(row.channel, row.target) }}
            </span>
            <TaskyBadge
              :tone="ROW_STATUS[row.status].tone"
              :icon="ROW_STATUS[row.status].icon"
              :label="__(ROW_STATUS[row.status].label)"
            />
            <span
              v-if="row.status === 'Queued' && row.publish_at"
              class="text-p-sm tabular-nums text-ink-gray-6"
            >
              {{ dayjs(row.publish_at).format("ddd D MMM, h:mm A") }}
            </span>
            <a
              v-if="row.permalink"
              :href="row.permalink"
              target="_blank"
              rel="noopener"
              class="ms-auto inline-flex items-center gap-1 rounded text-sm text-brand-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
            >
              <LucideExternalLink class="size-3.5" aria-hidden="true" />
              {{ __("View post") }}
            </a>
            <Button
              v-else-if="
                data.can_publish &&
                (row.status === 'Queued' || row.status === 'Sent')
              "
              type="button"
              variant="ghost"
              class="ms-auto"
              :label="__('Take off')"
              :loading="busy === `cancel-${row.channel}`"
              @click="unschedule(row.channel)"
            />
            <Button
              v-else-if="
                data.can_publish &&
                row.status === 'Failed' &&
                !data.blocked_reason
              "
              type="button"
              variant="ghost"
              class="ms-auto"
              :label="__('Retry')"
              @click="retrying = row"
            />
          </div>
          <p v-if="row.error" role="alert" class="text-p-sm text-danger">
            {{ row.error }}
            <template v-if="row.status === 'Queued'">
              {{ __("Trying again soon.") }}
            </template>
          </p>
          <p v-if="row.status === 'Sent'" class="text-p-sm text-ink-gray-6">
            {{
              __(
                "Postiz has it. The link shows here once the network has posted it."
              )
            }}
          </p>
        </li>
      </ul>

      <!-- what will be posted, and where -->
      <template
        v-if="data.can_publish && !data.blocked_reason && openChannels.length"
      >
        <fieldset class="flex flex-col gap-1">
          <legend class="mb-1 text-xs text-ink-gray-5">
            {{ __("Post to") }}
          </legend>
          <label
            v-for="c in openChannels"
            :key="c.name"
            class="flex min-h-11 flex-wrap items-center gap-x-2 text-base text-ink-gray-8"
            :class="c.problem && 'opacity-60'"
          >
            <input
              v-model="picked"
              type="checkbox"
              :value="c.name"
              :disabled="!!c.problem"
              class="size-4 text-brand"
            />
            <ChannelIcon :channel="iconFor(c.platform)" class="size-4" />
            <span class="min-w-0 truncate">
              {{ c.display_name || __(c.platform) }}
            </span>
            <span class="text-p-sm text-ink-gray-6">{{ __(c.platform) }}</span>
            <span
              v-if="c.problem"
              class="basis-full ps-6 text-p-sm text-ink-gray-6"
            >
              {{ c.problem }}
            </span>
          </label>
        </fieldset>

        <!-- the questions YouTube and TikTok need answered -->
        <div
          v-for="c in pickedNeedingAnswers"
          :key="`ask-${c.name}`"
          class="flex flex-col gap-3 rounded-lg border border-outline-gray-2 p-3"
        >
          <p class="flex items-center gap-2 text-sm-medium text-ink-gray-9">
            <ChannelIcon :channel="iconFor(c.platform)" class="size-4" />
            {{ c.display_name || __(c.platform) }}
          </p>
          <template v-if="c.platform === 'YouTube'">
            <FormControl
              v-model="answers[c.name].title"
              :label="__('Video title')"
              :description="
                __('{0} to {1} characters.', ...data.title_limits.youtube)
              "
            />
            <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <FormControl
                v-model="answers[c.name].visibility"
                type="select"
                :label="__('Visibility')"
                :options="YOUTUBE_VISIBILITY"
              />
              <FormControl
                v-model="answers[c.name].made_for_kids"
                type="select"
                :label="__('Made for kids')"
                :options="[
                  { label: __('Pick one'), value: '' },
                  ...MADE_FOR_KIDS,
                ]"
              />
            </div>
          </template>
          <template v-else>
            <FormControl
              v-model="answers[c.name].privacy_level"
              type="select"
              :label="__('Who can see it')"
              :options="[
                { label: __('Pick one'), value: '' },
                ...TIKTOK_PRIVACY,
              ]"
            />
            <FormControl
              v-model="answers[c.name].title"
              :label="__('Title (optional)')"
              :description="
                __('Up to {0} characters.', data.title_limits.tiktok)
              "
            />
          </template>
        </div>

        <div class="flex flex-col gap-1 text-p-sm text-ink-gray-7">
          <p v-if="data.media_problem" role="alert" class="text-danger">
            {{ data.media_problem }}
          </p>
          <p v-else-if="data.media.length">
            <span class="font-medium text-ink-gray-8">{{ __("Media:") }}</span>
            {{ data.media.map((m) => m.name).join(", ") }}
          </p>
          <p v-if="data.caption" class="line-clamp-3 whitespace-pre-line">
            <span class="font-medium text-ink-gray-8">{{
              __("Caption:")
            }}</span>
            {{ data.caption }}
          </p>
          <p v-else class="text-ink-gray-5">
            {{ __("No caption yet: add Sub copy to the post.") }}
          </p>
        </div>

        <TabButtons
          v-model="mode"
          :aria-label="__('When to publish')"
          :options="[
            { label: __('Publish now'), value: 'now' },
            { label: __('Schedule'), value: 'later' },
          ]"
        />
        <div
          v-if="mode === 'later'"
          class="grid grid-cols-1 gap-3 sm:grid-cols-2"
        >
          <FormControl v-model="date" type="date" :label="__('Date')" />
          <FormControl
            v-model="time"
            type="time"
            format="h:mm A"
            :interval="5"
            :label="__('Time')"
          />
        </div>

        <ErrorMessage :message="error || answerProblem" />
        <div class="flex justify-end">
          <Button
            type="button"
            variant="solid"
            :label="mode === 'now' ? __('Publish now') : __('Schedule')"
            :loading="busy === 'publish'"
            :disabled="
              !picked.length || !!data.media_problem || !!answerProblem
            "
            @click="publish(picked)"
          >
            <template #prefix>
              <component
                :is="mode === 'now' ? LucideSend : LucideCalendarClock"
                class="size-4"
                aria-hidden="true"
              />
            </template>
          </Button>
        </div>
      </template>
      <ErrorMessage v-else :message="error" />
    </template>

    <Dialog
      :model-value="!!retrying"
      :options="{ title: __('Send it again?'), size: 'sm' }"
      @update:model-value="(v: boolean) => !v && (retrying = null)"
    >
      <template #body-content>
        <p class="text-p-sm text-ink-gray-7">
          {{
            __(
              "Postiz may have published this. Check {0} before sending it again.",
              retrying ? channelName(retrying.channel, retrying.target) : ""
            )
          }}
        </p>
      </template>
      <template #actions>
        <div class="flex justify-end gap-2">
          <Button :label="__('Not now')" @click="retrying = null" />
          <Button
            variant="solid"
            :label="__('Send again now')"
            :loading="busy === 'publish'"
            @click="retry"
          />
        </div>
      </template>
    </Dialog>
  </section>
</template>

<script setup lang="ts">
import TaskyBadge from "@/components/TaskyBadge.vue";
import {
  type ChannelDefaults,
  iconFor,
  MADE_FOR_KIDS,
  ROW_STATUS,
  type RowStatus,
  TIKTOK_PRIVACY,
  YOUTUBE_VISIBILITY,
} from "@/pages/tasky/postizMeta";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import {
  Button,
  call,
  createResource,
  dayjs,
  Dialog,
  ErrorMessage,
  FormControl,
  TabButtons,
  toast,
} from "frappe-ui";
import { computed, onBeforeUnmount, reactive, ref, watch } from "vue";
import LucideCalendarClock from "~icons/lucide/calendar-clock";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideExternalLink from "~icons/lucide/external-link";
import LucideInfo from "~icons/lucide/info";
import LucideLock from "~icons/lucide/lock";
import LucideSend from "~icons/lucide/send";
import type { ContentPost } from "../constants";
import ChannelIcon from "./ChannelIcon.vue";

interface PublishRow {
  channel: string;
  target: string;
  status: RowStatus;
  publish_at?: string | null;
  permalink?: string | null;
  error?: string | null;
}
interface Channel {
  name: string;
  platform: string;
  display_name?: string | null;
  status: string;
  defaults: ChannelDefaults;
  problem?: string | null;
  suggested: boolean;
}
interface PublishState {
  enabled: boolean;
  project?: string | null;
  can_publish: boolean;
  blocked_reason?: string | null;
  media_problem?: string | null;
  media: { name: string; kind: string }[];
  caption: string;
  default_publish_at?: string | null;
  youtube_title?: string | null;
  title_limits: { youtube: [number, number]; tiktok: number };
  channels: Channel[];
  publishes: PublishRow[];
}
interface Answers {
  title: string;
  visibility: string;
  made_for_kids: string;
  privacy_level: string;
}

const props = defineProps<{ post: ContentPost | null; open: boolean }>();
const emit = defineEmits<{ (e: "changed"): void }>();

const picked = ref<string[]>([]);
const answers = reactive<Record<string, Answers>>({});
const mode = ref<"now" | "later">("now");
const date = ref("");
const time = ref("10:00");
const error = ref("");
const busy = ref<string | null>(null);
const retrying = ref<PublishRow | null>(null);

const state = createResource({
  url: "helpdesk.api.postiz.get_publish_state",
  makeParams: () => ({ post: props.post?.name }),
  onSuccess: keepPolling,
});
const data = computed(() => state.data as PublishState | undefined);

// a live post that can't go out through Postiz keeps its dialog for boosting alone
const shown = computed(() => {
  if (!data.value || data.value.publishes.length) return true;
  return (
    data.value.enabled &&
    !(props.post?.status === "Published" && data.value.blocked_reason)
  );
});

// a channel posting, or posted, isn't offered again; a failed one is, through Retry
const openChannels = computed(() => {
  const taken = new Set(data.value?.publishes.map((r) => r.channel));
  return (data.value?.channels ?? []).filter((c) => !taken.has(c.name));
});
const pickedNeedingAnswers = computed(() =>
  openChannels.value.filter(
    (c) =>
      picked.value.includes(c.name) &&
      (c.platform === "YouTube" || c.platform === "TikTok")
  )
);

const answerProblem = computed(() => {
  const limits = data.value?.title_limits;
  if (!limits) return "";
  for (const c of pickedNeedingAnswers.value) {
    const a = answers[c.name];
    if (c.platform === "YouTube") {
      const [low, high] = limits.youtube;
      const length = a.title.trim().length;
      if (length < low || length > high)
        return __(
          "The YouTube title must be {0} to {1} characters.",
          low,
          high
        );
      if (!a.made_for_kids)
        return __("Say whether the YouTube video is made for kids.");
    } else {
      if (!a.privacy_level) return __("Pick who can see the TikTok video.");
      if (a.title.length > limits.tiktok)
        return __("The TikTok title is up to {0} characters.", limits.tiktok);
    }
  }
  return "";
});

function channelName(channel: string, target: string) {
  const c = data.value?.channels.find((x) => x.name === channel);
  return c?.display_name || __(target);
}

// the rows change by themselves (the worker, the poll), so look again while one is open
let timer: ReturnType<typeof setTimeout> | undefined;
function keepPolling(next: PublishState) {
  clearTimeout(timer);
  if (
    props.open &&
    next.publishes.some((r) =>
      ["Queued", "Publishing", "Sent"].includes(r.status)
    )
  )
    timer = setTimeout(() => state.reload(), 5000);
}
onBeforeUnmount(() => clearTimeout(timer));

function startAnswers(next: PublishState) {
  for (const c of next.channels)
    answers[c.name] = {
      title: c.platform === "YouTube" ? next.youtube_title || "" : "",
      visibility: c.defaults.visibility || "public",
      made_for_kids: c.defaults.made_for_kids || "",
      privacy_level: c.defaults.privacy_level || "",
    };
}

watch(
  () => [props.open, props.post?.name],
  ([isOpen]) => {
    clearTimeout(timer);
    if (!isOpen || !props.post) return;
    error.value = "";
    mode.value = "now";
    state.reload().then((next: PublishState | undefined) => {
      if (!next) return;
      startAnswers(next);
      const taken = new Set(next.publishes.map((r) => r.channel));
      picked.value = next.channels
        .filter((c) => c.suggested && !c.problem && !taken.has(c.name))
        .map((c) => c.name);
      const planned = dayjs(next.default_publish_at || undefined);
      date.value = planned.format("YYYY-MM-DD");
      time.value = planned.format("HH:mm");
    });
  },
  { immediate: true }
);

// only what was answered: an empty box leaves the channel's default in place
function answered(values: Partial<Answers>) {
  return Object.fromEntries(Object.entries(values).filter(([, v]) => v));
}

function settingsFor(channels: string[]) {
  const out: Record<string, Partial<Answers>> = {};
  for (const name of channels) {
    const c = data.value?.channels.find((x) => x.name === name);
    const a = answers[name];
    if (!c || !a) continue;
    if (c.platform === "YouTube")
      out[name] = answered({
        title: a.title.trim(),
        visibility: a.visibility,
        made_for_kids: a.made_for_kids,
      });
    else if (c.platform === "TikTok")
      out[name] = answered({
        title: a.title.trim(),
        privacy_level: a.privacy_level,
      });
  }
  return out;
}

async function publish(channels: string[], now = mode.value === "now") {
  error.value = "";
  busy.value = "publish";
  try {
    await call("helpdesk.api.postiz.publish", {
      post: props.post!.name,
      channels,
      publish_at: now ? undefined : `${date.value} ${time.value}:00`,
      settings: settingsFor(channels),
    });
    toast.success(
      now
        ? __("Sending now. This updates when it's live.")
        : __("Scheduled. The hub sends it at that time.")
    );
    await state.reload();
    emit("changed");
    return true;
  } catch (e) {
    error.value = errorText(e, __("Couldn't publish. Try again."));
    return false;
  } finally {
    busy.value = null;
  }
}

async function retry() {
  if (!retrying.value) return;
  await publish([retrying.value.channel], true);
  retrying.value = null;
}

async function unschedule(channel: string) {
  error.value = "";
  busy.value = `cancel-${channel}`;
  try {
    await call("helpdesk.api.postiz.unschedule", {
      post: props.post!.name,
      channel,
    });
    await state.reload();
    emit("changed");
  } catch (e) {
    error.value = errorText(e, __("Couldn't take it off. Try again."));
  } finally {
    busy.value = null;
  }
}
</script>
