<template>
  <!-- one overtime sheet: the day, the tasks, why, and for whoever decides what the hub found -->
  <article
    :id="`overtime-${sheet.name}`"
    class="flex min-w-0 flex-col rounded-xl border bg-surface-base"
    :class="highlighted ? 'border-brand' : 'border-outline-gray-2'"
    :aria-label="`${sheet.full_name}, ${day}`"
  >
    <header class="flex items-start justify-between gap-3 px-4 py-3.5">
      <div class="flex min-w-0 items-center gap-3">
        <PersonAvatar v-if="team" :name="sheet.full_name" size="lg" />
        <div class="min-w-0">
          <h2 class="truncate text-base font-semibold text-ink-gray-9">
            {{ team ? sheet.full_name : day }}
          </h2>
          <p class="mt-0.5 text-p-sm tabular-nums text-ink-gray-6">
            <template v-if="team">{{ day }}, </template>{{ hoursOfDay }}
          </p>
        </div>
      </div>
      <TaskyBadge
        :tone="STATUS_TONES[sheet.status]"
        :label="__(sheet.status)"
      />
    </header>

    <p
      class="border-t border-outline-gray-1 px-4 py-3 text-base tabular-nums text-ink-gray-8"
    >
      {{
        sheet.normal_hours
          ? __(
              "{0} in all: {1} normal and {2} overtime.",
              formatEstimate(sheet.normal_hours + sheet.hours),
              formatEstimate(sheet.normal_hours),
              formatEstimate(sheet.hours)
            )
          : __("{0} overtime.", formatEstimate(sheet.hours))
      }}
      <template v-if="sheet.status === 'Partly approved'">
        {{ __("{0} approved.", formatEstimate(sheet.approved_hours)) }}
      </template>
    </p>

    <table class="w-full border-t border-outline-gray-1 text-sm">
      <thead>
        <tr class="bg-surface-gray-1 text-xs text-ink-gray-6">
          <th scope="col" class="px-4 py-2 text-left font-medium">
            {{ __("Task") }}
          </th>
          <th
            v-for="label in [__('Expected'), __('Taken')]"
            :key="label"
            scope="col"
            class="hidden w-20 whitespace-nowrap px-2 py-2 text-right font-medium sm:table-cell"
          >
            {{ label }}
          </th>
          <th scope="col" class="w-24 px-4 py-2 text-right font-medium">
            {{ __("Overtime") }}
          </th>
        </tr>
      </thead>
      <tbody>
        <template v-for="row in sheet.tasks" :key="row.row">
          <tr class="border-t border-outline-gray-1 align-top">
            <td class="px-4 pt-3">
              <RouterLink
                :to="{ name: 'MyWork', query: { task: row.task } }"
                class="break-words font-medium text-ink-gray-9 hover:underline"
              >
                {{ row.subject }}
              </RouterLink>
              <p v-if="row.project_name" class="mt-0.5 text-xs text-ink-gray-6">
                {{ row.project_name }}
              </p>
              <p class="mt-1 text-xs tabular-nums text-ink-gray-6 sm:hidden">
                {{
                  __(
                    "Expected {0}, taken {1}",
                    formatEstimate(row.expected),
                    formatEstimate(row.taken)
                  )
                }}
              </p>
            </td>
            <td
              class="hidden whitespace-nowrap px-2 pt-3 text-right tabular-nums text-ink-gray-7 sm:table-cell"
            >
              {{ formatEstimate(row.expected) }}
            </td>
            <td
              class="hidden whitespace-nowrap px-2 pt-3 text-right tabular-nums sm:table-cell"
              :class="
                row.expected && row.taken > row.expected
                  ? 'font-medium text-danger'
                  : 'text-ink-gray-7'
              "
            >
              {{ formatEstimate(row.taken) }}
            </td>
            <td
              class="whitespace-nowrap px-4 pt-3 text-right font-medium tabular-nums text-ink-gray-9"
            >
              <TextInput
                v-if="mode === 'part'"
                v-model.number="part[row.row]"
                type="number"
                min="0"
                step="0.25"
                :max="row.hours"
                :aria-label="__('Hours to approve for {0}', row.subject)"
              />
              <template v-else>{{ formatEstimate(row.hours) }}</template>
            </td>
          </tr>
          <tr>
            <td
              colspan="4"
              class="whitespace-pre-line break-words px-4 pb-3 pt-1 text-p-sm text-ink-gray-7"
            >
              {{ row.work_done }}
            </td>
          </tr>
        </template>
      </tbody>
    </table>

    <div
      class="flex flex-1 flex-col gap-3 border-t border-outline-gray-1 px-4 py-3.5"
    >
      <div>
        <h3 class="text-xs text-ink-gray-5">
          {{ __("Why it could not wait") }}
        </h3>
        <p
          class="mt-1 whitespace-pre-line break-words text-p-base text-ink-gray-8"
        >
          {{ sheet.reason }}
        </p>
      </div>

      <section v-if="sheet.verdict" class="rounded-lg bg-surface-gray-1 p-3">
        <h3
          class="flex items-center justify-between gap-2 text-sm font-medium text-ink-gray-9"
        >
          {{ __("Was it needed?") }}
          <TaskyBadge
            :tone="VERDICT_TONES[sheet.verdict]"
            :label="__(sheet.verdict)"
          />
        </h3>
        <p v-if="sheet.verdict_note" class="mt-1 text-p-sm text-ink-gray-7">
          {{ sheet.verdict_note }}
        </p>
        <ul role="list" class="mt-2 flex flex-col gap-1.5">
          <li
            v-for="point in sheet.points"
            :key="point.text"
            class="flex items-start gap-2 text-p-sm text-ink-gray-7"
          >
            <component
              :is="MARKS[point.mark].icon"
              class="mt-0.5 size-4 shrink-0"
              :class="MARKS[point.mark].ink"
              aria-hidden="true"
            />
            <span class="sr-only">{{ MARKS[point.mark].label }}</span>
            {{ point.text }}
          </li>
        </ul>
        <p v-if="sheet.can_decide" class="mt-2 text-xs text-ink-gray-5">
          {{ __("A suggestion only. You decide.") }}
        </p>
      </section>

      <p v-if="sheet.decided_by" class="text-p-sm text-ink-gray-7">
        {{ __("Decided by {0}.", sheet.decided_by) }}
        {{ sheet.decision_note }}
      </p>

      <Textarea
        v-if="mode"
        v-model="note"
        :label="
          mode === 'part'
            ? __('Why not all of it?')
            : __('Why is it not approved?')
        "
        :rows="2"
        required
      />
      <p
        v-if="problem"
        role="alert"
        class="rounded-md bg-danger-soft px-3 py-2 text-p-sm text-danger"
      >
        {{ problem }}
      </p>

      <div v-if="sheet.can_decide" class="mt-auto flex flex-wrap gap-2 pt-1">
        <template v-if="mode">
          <Button
            variant="solid"
            :label="
              mode === 'part'
                ? __('Approve {0}', formatEstimate(partTotal))
                : __('Decline')
            "
            :loading="deciding.loading"
            :disabled="!note.trim() || (mode === 'part' && !partTotal)"
            @click="decide(mode === 'part')"
          />
          <Button :label="__('Cancel')" @click="mode = ''" />
        </template>
        <template v-else>
          <Button
            variant="solid"
            :label="__('Approve {0}', formatEstimate(sheet.hours))"
            :loading="deciding.loading"
            @click="decide(true)"
          />
          <Button :label="__('Approve part of it')" @click="startPart" />
          <Button :label="__('Decline')" @click="mode = 'decline'" />
        </template>
      </div>
      <div v-else-if="sheet.can_withdraw" class="mt-auto pt-1">
        <Button
          :label="__('Take it back')"
          :loading="withdrawing.loading"
          @click="withdrawing.submit({ name: sheet.name })"
        />
      </div>
    </div>
  </article>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import TaskyBadge from "@/components/TaskyBadge.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import {
  Button,
  TextInput,
  Textarea,
  createResource,
  dayjs,
  toast,
} from "frappe-ui";
import { computed, ref } from "vue";
import { RouterLink } from "vue-router";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideInfo from "~icons/lucide/info";
import { STATUS_TONES, VERDICT_TONES, type OvertimeSheet } from "../overtime";
import { formatEstimate } from "../taskMeta";

const props = defineProps<{
  sheet: OvertimeSheet;
  /** other people's sheets: the person leads the card */
  team?: boolean;
  highlighted?: boolean;
}>();
const emit = defineEmits<{ changed: [] }>();

const MARKS = {
  fair: { icon: LucideCircleCheck, ink: "text-success", label: __("Fair") },
  check: { icon: LucideCircleAlert, ink: "text-warning", label: __("Check") },
  note: { icon: LucideInfo, ink: "text-ink-gray-5", label: __("Note") },
};

const mode = ref<"" | "part" | "decline">("");
const part = ref<Record<string, number | string>>({});
const note = ref("");
const problem = ref("");

const day = computed(() => dayjs(props.sheet.date).format("dddd, D MMM"));
const hoursOfDay = computed(() => {
  const time = (value: string) => dayjs(value).format("HH:mm");
  return __(
    "{0} to {1}",
    time(props.sheet.from_time),
    time(props.sheet.to_time)
  );
});
const partTotal = computed(
  () =>
    Math.round(
      props.sheet.tasks.reduce(
        (n, r) => n + (Number(part.value[r.row]) || 0),
        0
      ) * 100
    ) / 100
);

function startPart() {
  part.value = Object.fromEntries(
    props.sheet.tasks.map((r) => [r.row, r.hours])
  );
  mode.value = "part";
}

const onError = (error: any) => {
  problem.value = errorText(error, __("Couldn't save it. Try again."));
};
const deciding = createResource({
  url: "helpdesk.api.task_time.decide_overtime",
  onSuccess() {
    toast.success(__("{0} is told", props.sheet.full_name));
    mode.value = "";
    emit("changed");
  },
  onError,
});
function decide(approve: boolean) {
  problem.value = "";
  deciding.submit({
    name: props.sheet.name,
    approve: approve ? 1 : 0,
    hours: mode.value === "part" ? part.value : null,
    note: note.value,
  });
}
const withdrawing = createResource({
  url: "helpdesk.api.task_time.withdraw_overtime",
  onSuccess() {
    toast.success(__("Taken back"));
    emit("changed");
  },
  onError,
});
</script>
