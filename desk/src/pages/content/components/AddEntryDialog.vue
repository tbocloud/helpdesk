<template>
  <Dialog v-model:open="open" :options="{ size: '2xl' }" :dismissible="false">
    <template #body-title>
      <div class="flex flex-col gap-0.5">
        <h3 class="text-xl-semibold text-ink-gray-9">
          {{ __("Add content entry") }}
        </h3>
        <p v-if="form.customer" class="text-p-sm text-ink-gray-5">
          {{ form.branch || form.customer }}
          <template v-if="form.date"
            >· {{ dayjs(form.date).format("dddd, D MMMM") }}</template
          >
        </p>
      </div>
    </template>
    <template #body-content>
      <form
        id="add-entry-form"
        class="flex flex-col gap-4"
        @submit.prevent="save(false)"
      >
        <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div class="flex min-w-0 flex-col gap-1.5">
            <Link
              v-model="form.customer"
              doctype="HD Customer"
              :label="__('Customer') + ' *'"
              :placeholder="__('Select customer')"
            />
            <ContentProjectNote
              :customer="form.customer"
              :branch="form.branch"
            />
          </div>
          <BranchSelect
            v-model="form.branch"
            :customer="form.customer"
            :label="__('Branch')"
            :description="
              __(
                'Its own plan, approvers and Meta page. Whole customer: the head office.'
              )
            "
          />
          <FormControl
            v-model="form.campaign"
            :label="__('Campaign (optional)')"
            :placeholder="__('e.g. Diwali 2026')"
            maxlength="140"
          />
          <FormControl
            v-model="form.date"
            type="date"
            :label="__('Posting date') + ' *'"
            required
          />
          <FormControl
            v-model="form.time"
            type="time"
            format="h:mm A"
            :interval="5"
            :label="__('Posting time') + ' *'"
            required
          />
          <FormControl
            v-model="form.special_day"
            class="sm:col-span-2"
            :label="__('Special day (optional)')"
            :placeholder="__('e.g. Diwali, Brand anniversary')"
            :description="__('Highlighted on the calendar.')"
            maxlength="140"
          />
        </div>

        <fieldset class="flex flex-col gap-1.5">
          <legend class="mb-1.5 text-xs text-ink-gray-5">
            {{ __("Platforms") }}
          </legend>
          <div class="flex flex-wrap gap-1.5">
            <ChipToggle
              v-for="channel in platforms"
              :key="channel"
              :label="channel"
              :pressed="form.channels.includes(channel)"
              @toggle="toggleChannel(channel)"
            >
              <template #icon>
                <ChannelIcon :channel="channel" class="size-4 shrink-0" />
              </template>
            </ChipToggle>
            <AddOptionChip
              kind="platform"
              :label="__('Add platform')"
              :placeholder="__('e.g. Threads')"
              @added="addChannel"
            />
          </div>
          <div
            v-if="form.channels.length > 1"
            class="mt-1 flex flex-col gap-1 rounded-lg bg-surface-gray-1 px-3 py-2.5"
          >
            <FormControl
              v-model="separate"
              type="checkbox"
              :label="__('Create a separate post for each platform')"
            />
            <p class="ps-6 text-p-sm text-ink-gray-5">
              {{
                separate
                  ? __(
                      "{0} posts, one per platform. Each can be scheduled, approved and published on its own.",
                      String(form.channels.length)
                    )
                  : __(
                      "1 post that goes out on {0}. It is scheduled, approved and published once.",
                      form.channels.join(", ")
                    )
              }}
            </p>
          </div>
        </fieldset>

        <fieldset class="flex flex-col gap-1.5">
          <legend class="mb-1.5 text-xs text-ink-gray-5">
            {{ __("Post type") }}
          </legend>
          <div class="flex flex-wrap gap-1.5" role="radiogroup">
            <ChipToggle
              v-for="format in postTypes"
              :key="format"
              :label="format"
              role="radio"
              :pressed="form.format === format"
              @toggle="form.format = format"
            >
              <template #icon>
                <PostTypeIcon :post-type="format" class="size-4 shrink-0" />
              </template>
            </ChipToggle>
            <AddOptionChip
              kind="postType"
              :label="__('Add post type')"
              :placeholder="__('e.g. Infographic')"
              @added="(name) => (form.format = name)"
            />
          </div>
        </fieldset>

        <FormControl
          :model-value="form.concept"
          type="textarea"
          :rows="2"
          :label="__('Concept')"
          :placeholder="
            __('e.g. Mother and daughter, a scripted emotional reel')
          "
          @update:model-value="(v: string) => (form.concept = joinMalayalamSigns(v))"
        />

        <!-- one point per line: Enter starts the next point, so three points read as
             three lines, each at the left edge, and the box grows with them. Tidied on
             blur and save, not per keystroke: rewriting the value moved the cursor to
             the end, so an Enter between two points was dropped -->
        <FormControl
          ref="titleInput"
          :model-value="form.title"
          type="textarea"
          :rows="3"
          class="[&_textarea]:max-h-64 [&_textarea]:min-h-20 [&_textarea]:[field-sizing:content]"
          :label="__('Copy')"
          :description="__('One point per line')"
          :placeholder="__('e.g. Diwali offer carousel')"
          @update:model-value="(v: string) => (form.title = v)"
          @blur="form.title = copyPoints(form.title)"
        />

        <div class="flex flex-col gap-1.5">
          <div class="flex items-center justify-between">
            <label for="entry-caption" class="text-xs text-ink-gray-5">{{
              __("Sub Copy")
            }}</label>
            <span
              class="font-mono text-xs tabular-nums"
              :class="captionTooLong ? 'text-danger' : 'text-ink-gray-5'"
              >{{ form.caption.length.toLocaleString() }} /
              {{ CAPTION_LIMIT.toLocaleString() }}</span
            >
          </div>
          <textarea
            id="entry-caption"
            v-model="form.caption"
            rows="4"
            class="form-textarea w-full resize-y rounded border-0 bg-surface-gray-2 text-p-base text-ink-gray-8 placeholder-ink-gray-4 focus:bg-surface-base focus:ring-2 focus:ring-outline-gray-3"
            :placeholder="__('Write the caption here')"
          />
          <p v-if="captionTooLong" class="text-xs text-danger" role="alert">
            {{ __("Instagram cuts captions off after 2,200 characters.") }}
          </p>
        </div>

        <FormControl
          v-model="form.reference_link"
          type="url"
          inputmode="url"
          :label="__('Reference link')"
          :placeholder="__('https://…')"
          :description="
            __('An example, a source or the drive folder to follow.')
          "
        />

        <FormControl
          v-model="form.brief"
          type="textarea"
          :rows="2"
          :label="__('Description')"
          :placeholder="__('What should the design or video look like?')"
        />
        <FormControl
          v-model="form.hashtags"
          :label="__('Hashtags')"
          :placeholder="__('#diwali #offers')"
        />

        <div class="flex flex-col gap-1.5">
          <span class="text-xs text-ink-gray-5">{{
            __("Team · filled in from this customer's last post")
          }}</span>
          <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <RoleHoursField
              v-for="role in TEAM_ROLES"
              :key="role.field"
              v-model:people="team[role.field]"
              v-model:hours="hours[role.field]"
              :label="__(role.label)"
            />
          </div>
        </div>

        <FormControl
          v-model="form.task_mode"
          type="select"
          :label="__('Tasks')"
          :options="TASK_MODES"
          :description="taskModeHint"
        />

        <ErrorMessage :message="error" />
      </form>
    </template>
    <template #actions>
      <div class="flex flex-wrap items-center justify-end gap-2">
        <Button :label="__('Cancel')" @click="open = false" />
        <Button
          :label="__('Save and add next')"
          :loading="saving === 'next'"
          :disabled="!!saving"
          @click="save(true)"
        />
        <Button
          variant="solid"
          type="submit"
          form="add-entry-form"
          :loading="saving === 'close'"
          :disabled="!!saving"
          :label="
            form.channels.length > 1 && separate
              ? __('Save {0} posts', String(form.channels.length))
              : __('Save entry')
          "
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { Link } from "@/components";
import { __ } from "@/translation";
import {
  Button,
  call,
  dayjs,
  Dialog,
  ErrorMessage,
  FormControl,
  toast,
} from "frappe-ui";
import { computed, nextTick, reactive, ref, watch } from "vue";
import {
  copyPoints,
  joinMalayalamSigns,
  TEAM_ROLES,
  type TeamRole,
  textToHtml,
} from "../constants";
import { useContentOptions } from "../contentOptions";
import BranchSelect from "./BranchSelect.vue";
import ContentProjectNote from "./ContentProjectNote.vue";
import AddOptionChip from "./AddOptionChip.vue";
import ChannelIcon from "./ChannelIcon.vue";
import ChipToggle from "./ChipToggle.vue";
import PostTypeIcon from "./PostTypeIcon.vue";
import RoleHoursField from "./RoleHoursField.vue";

// off by default: several platforms make one post unless asked otherwise
const separate = ref(false);
const CAPTION_LIMIT = 2200;

const props = defineProps<{
  customer?: string;
  branch?: string;
  date?: string;
  // set when adding from an occasion chip
  specialDay?: string;
}>();
const open = defineModel<boolean>("open", { default: false });
const emit = defineEmits<{ (e: "saved"): void }>();

const EMPTY = {
  customer: "",
  branch: "",
  campaign: "",
  special_day: "",
  date: "",
  time: "10:00",
  channels: ["Instagram"] as string[],
  format: "Post",
  concept: "",
  title: "",
  caption: "",
  reference_link: "",
  brief: "",
  hashtags: "",
  task_mode: "One task per person",
};
// everyone on each role, the main person first
const emptyTeam = (): Record<TeamRole, string[]> => ({
  writer: [],
  designer: [],
  video_editor: [],
  marketer: [],
});
const team = reactive(emptyTeam());
// each role's estimated hours; empty leaves the task's estimate to AI
const emptyHours = (): Record<TeamRole, number | string | null> => ({
  writer: null,
  designer: null,
  video_editor: null,
  marketer: null,
});
const hours = reactive(emptyHours());
const { platforms, postTypes } = useContentOptions();

const TASK_MODES = [
  { label: __("One task per person"), value: "One task per person" },
  { label: __("One task for the post"), value: "One task for the post" },
  { label: __("No tasks"), value: "No tasks" },
];
const form = reactive({ ...EMPTY, channels: [...EMPTY.channels] });
const error = ref("");
const saving = ref<"" | "next" | "close">("");
const titleInput = ref();

const captionTooLong = computed(() => form.caption.length > CAPTION_LIMIT);

const taskModeHint = computed(() => {
  if (form.task_mode === "One task for the post")
    return __("One task shared by everyone above, in their My Work.");
  if (form.task_mode === "No tasks")
    return __("The post is tracked on the calendar only.");
  return __(
    "Each role gets a task, shared by everyone on it and due before the publish date. Finishing one moves the post on."
  );
});

watch(open, (isOpen) => {
  if (!isOpen) return;
  separate.value = false;
  error.value = "";
  Object.assign(form, EMPTY, {
    channels: [...EMPTY.channels],
    customer: props.customer || "",
    branch: props.branch || "",
    date: props.date || "",
    special_day: props.specialDay || "",
  });
  Object.assign(team, emptyTeam());
  Object.assign(hours, emptyHours());
  loadTeam();
});

// a branch has its own team, so its last post's people come first
watch(
  () => [form.customer, form.branch],
  ([customer, branch], [previousCustomer, previousBranch]) => {
    if (
      open.value &&
      (customer !== previousCustomer || branch !== previousBranch)
    )
      loadTeam();
  }
);

async function loadTeam() {
  if (!form.customer) return;
  try {
    const last = await call("helpdesk.api.content_board.get_team_defaults", {
      customer: form.customer,
      branch: form.branch || undefined,
    });
    for (const role of TEAM_ROLES)
      team[role.field] = [...(last[role.field] || [])];
  } catch {
    // defaults are a convenience; the entry can still be saved without them
  }
}

function addChannel(channel: string) {
  if (!form.channels.includes(channel))
    form.channels = [...form.channels, channel];
}

function toggleChannel(channel: string) {
  form.channels = form.channels.includes(channel)
    ? form.channels.filter((c) => c !== channel)
    : [...form.channels, channel];
}

async function save(addNext: boolean) {
  error.value = "";
  if (!form.customer) return (error.value = __("Select a customer"));
  if (!form.date) return (error.value = __("Pick the posting date"));
  if (!form.time) return (error.value = __("Pick the posting time"));
  if (!form.channels.length)
    return (error.value = __("Pick at least one platform"));

  saving.value = addNext ? "next" : "close";
  try {
    const names = await call("helpdesk.api.content_board.add_entries", {
      channels: form.channels,
      separate: separate.value ? 1 : 0,
      values: {
        customer: form.customer,
        branch: form.branch || null,
        campaign: form.campaign.trim(),
        special_day: form.special_day.trim(),
        title: copyPoints(form.title).trim(),
        format: form.format,
        status: "Drafting",
        publish_on: `${form.date} ${form.time}:00`,
        caption: textToHtml(form.caption),
        reference_link: form.reference_link.trim(),
        brief: form.brief,
        concept: form.concept.trim(),
        hashtags: form.hashtags,
        task_mode: form.task_mode,
        ...Object.fromEntries(
          TEAM_ROLES.map((r) => [`${r.field}_hours`, hours[r.field] || null])
        ),
      },
      team,
    });
    toast.success(
      names.length > 1
        ? __("{0} posts added", String(names.length))
        : __("Entry added")
    );
    emit("saved");
    if (!addNext) {
      open.value = false;
      return;
    }
    // keep customer, date, platforms, team and hours; clear what is specific to one post
    Object.assign(form, {
      concept: "",
      title: "",
      caption: "",
      reference_link: "",
      brief: "",
      hashtags: "",
    });
    await nextTick();
    titleInput.value?.$el?.querySelector("textarea")?.focus();
  } catch (e: any) {
    error.value = e?.messages?.[0] || __("Couldn't save the entry");
  } finally {
    saving.value = "";
  }
}
</script>
