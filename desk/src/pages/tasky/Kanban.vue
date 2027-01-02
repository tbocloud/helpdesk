<template>
  <div class="flex h-full flex-col">
    <!-- without a project it's the person's own board, across all their projects -->
    <LayoutHeader
      v-if="!projectId"
      :title="__('My board')"
      :subtitle="
        __('Your tasks from every project, by status. Drag a card to move it.')
      "
    >
      <template #right-header>
        <Button
          size="md"
          :label="__('Refresh')"
          :loading="kanban.loading && !!kanban.data"
          @click="kanban.reload()"
        >
          <template #icon>
            <LucideRefreshCw class="size-[18px]" aria-hidden="true" />
          </template>
        </Button>
        <Button
          variant="solid"
          size="md"
          :label="__('New task')"
          @click="showNewTask = true"
        >
          <template #prefix
            ><LucidePlus class="size-[18px]" aria-hidden="true"
          /></template>
        </Button>
      </template>
    </LayoutHeader>
    <ProjectNav
      v-else
      ref="nav"
      :project-id="projectId"
      :phases="phaseNames"
      @task-created="kanban.reload()"
    >
      <template #actions>
        <Button
          size="md"
          :label="__('Refresh')"
          :loading="kanban.loading && !!kanban.data"
          @click="kanban.reload()"
        >
          <template #icon>
            <LucideRefreshCw class="size-[18px]" aria-hidden="true" />
          </template>
        </Button>
      </template>
    </ProjectNav>

    <div
      v-if="!projectId || showSearch"
      class="mx-4 mt-5 flex shrink-0 flex-wrap items-center gap-x-4 gap-y-2.5 md:mx-8"
    >
      <!-- as wide as a column, so it lines up with the first one -->
      <TextInput
        v-if="showSearch"
        v-model="search"
        type="search"
        size="md"
        variant="outline"
        class="w-full md:w-72 [&_input::-webkit-search-cancel-button]:hidden"
        :class="{ '[&_input]:pe-24': searchWords.length }"
        :placeholder="
          projectId
            ? __('Search tasks or people')
            : __('Search tasks or projects')
        "
        :aria-label="__('Search the board')"
      >
        <template #prefix>
          <LucideSearch
            class="size-[18px] text-ink-gray-6"
            aria-hidden="true"
          />
        </template>
        <template #suffix>
          <span
            class="text-xs tabular-nums text-ink-gray-6"
            role="status"
            :aria-label="
              searchWords.length
                ? __('{0} of {1} tasks', String(shownCount), String(totalTasks))
                : undefined
            "
          >
            <template v-if="searchWords.length">
              {{ __("{0} of {1}", String(shownCount), String(totalTasks)) }}
            </template>
          </span>
          <button
            v-if="search"
            type="button"
            class="touch-target ml-1.5 flex size-5 items-center justify-center rounded text-ink-gray-6 hover:bg-surface-gray-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-4"
            :aria-label="__('Clear the search')"
            :title="__('Clear the search')"
            @click="search = ''"
          >
            <LucideX class="size-3.5" aria-hidden="true" />
          </button>
        </template>
      </TextInput>
      <DayProgress
        v-if="!projectId"
        ref="dayProgress"
        class="min-w-0 flex-[1_1_100%] md:flex-[1_1_480px]"
      />
    </div>

    <div class="min-h-0 flex-1 overflow-hidden">
      <TaskyState
        v-if="kanban.error && !kanban.data"
        class="mx-4 mt-5 rounded-xl border border-outline-gray-2 bg-surface-base py-14 md:mx-8"
        error
        :icon="LucideCircleAlert"
        :title="__('Couldn\'t load the board')"
        :message="loadErrorMessage(kanban.error)"
      >
        <Button :label="__('Retry')" @click="kanban.reload()" />
      </TaskyState>

      <!-- Loading -->
      <div
        v-else-if="!kanban.data"
        class="flex h-full gap-4 overflow-x-auto px-4 pb-6 pt-5 md:px-8"
        aria-busy="true"
      >
        <div
          v-for="col in columnList"
          :key="col.key"
          class="flex w-72 shrink-0 flex-col gap-2.5"
        >
          <div
            class="mx-1 my-2 h-4 w-24 animate-pulse rounded bg-surface-gray-3"
          />
          <div
            v-for="i in 3"
            :key="i"
            class="flex flex-col gap-2 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
          >
            <div class="h-3.5 w-4/5 animate-pulse rounded bg-surface-gray-3" />
            <div class="h-3 w-1/3 animate-pulse rounded bg-surface-gray-3" />
          </div>
        </div>
      </div>

      <div v-else class="flex h-full flex-col">
        <p
          v-if="totalTasks === 0"
          class="mx-4 mt-5 flex items-center gap-2 rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-3 text-p-sm text-ink-gray-6 md:mx-8"
        >
          <LucideInfo
            class="size-4 shrink-0 text-ink-gray-6"
            aria-hidden="true"
          />
          {{
            projectId
              ? __(
                  "This board is empty. Add a task, or generate one from a template on the Checklist tab."
                )
              : __(
                  "No tasks assigned to you. Tasks given to you in any project show up here."
                )
          }}
        </p>

        <div
          ref="board"
          class="flex min-h-0 flex-1 gap-4 overflow-x-auto px-4 pb-6 pt-5 md:px-8"
          @dragover="scrollNearEdge"
          @dragleave="onBoardDragLeave"
          @drop="stopEdgeScroll"
        >
          <section
            v-for="col in orderedColumns.map((key) => ({ key }))"
            :key="col.key"
            class="relative flex w-72 shrink-0 flex-col rounded-2xl p-2 transition-colors"
            :class="[
              dragOverCol === col.key
                ? 'bg-surface-gray-4 ring-2 ring-inset ring-brand/40'
                : 'bg-surface-gray-3',
              { 'opacity-50': draggingColumn === col.key },
            ]"
            :aria-labelledby="`col-${col.key}`"
            @dragover.prevent="onColumnDragOver($event, col.key)"
            @dragleave="onColumnDragLeave($event)"
            @drop.prevent="onColumnDrop($event, col.key)"
          >
            <div
              v-if="columnDrop?.key === col.key && draggingColumn !== col.key"
              class="pointer-events-none absolute inset-y-1 w-0.5 rounded-full bg-brand"
              :class="columnDrop.before ? '-left-2' : '-right-2'"
              aria-hidden="true"
            />
            <header
              class="group flex cursor-grab items-center justify-between gap-2 px-2 py-2.5 active:cursor-grabbing"
              draggable="true"
              :title="__('Drag to move this column')"
              @dragstart="onColumnDragStart($event, col.key)"
              @dragend="onColumnDragEnd"
            >
              <h2
                :id="`col-${col.key}`"
                class="flex items-center gap-2.5 text-[13px] font-semibold text-ink-gray-9"
              >
                <span
                  class="size-2 shrink-0 rounded-full"
                  :class="columnTone(col.key).dot"
                  aria-hidden="true"
                />
                {{ __(taskStatusMeta(col.key).label) }}
              </h2>
              <button
                type="button"
                class="ml-auto rounded text-ink-gray-5 opacity-0 hover:text-ink-gray-7 focus-visible:opacity-100 group-hover:opacity-100"
                :aria-label="
                  __(
                    'Move the {0} column: left and right arrow keys',
                    __(taskStatusMeta(col.key).label)
                  )
                "
                @keydown.left.prevent="stepColumn(col.key, -1)"
                @keydown.right.prevent="stepColumn(col.key, 1)"
              >
                <LucideGripHorizontal class="size-4" aria-hidden="true" />
              </button>
              <span
                class="min-w-[24px] rounded-full bg-surface-base px-[7px] py-0.5 text-center text-xs font-semibold tabular-nums text-ink-gray-9 shadow-[0_1px_2px_rgb(15_23_42/0.06)]"
                :aria-label="
                  __('{0} tasks', String(shownTasks[col.key]?.length ?? 0))
                "
              >
                {{ shownTasks[col.key]?.length ?? 0 }}
              </span>
            </header>

            <div
              class="flex min-h-[120px] flex-1 flex-col gap-2.5 overflow-y-auto px-1 pb-1"
              role="list"
            >
              <div
                v-if="!shownTasks[col.key]?.length"
                class="flex min-h-[420px] flex-1 flex-col items-center justify-center gap-2.5 rounded-xl border-2 border-dashed border-outline-gray-3 bg-surface-gray-1 px-6 py-6 text-center text-[13px] text-ink-gray-6"
              >
                <component
                  :is="taskStatusMeta(col.key).icon"
                  class="size-6"
                  :class="columnTone(col.key).icon"
                  aria-hidden="true"
                />
                {{
                  columnTasks[col.key]?.length
                    ? __("No matching tasks")
                    : col.key === "Completed"
                    ? __("Drop a task here to complete it")
                    : col.key === ON_HOLD
                    ? __("Drop a task here to put it on hold")
                    : __("No tasks")
                }}
              </div>

              <article
                v-for="task in shownTasks[col.key]"
                :key="task.name"
                role="listitem"
                :draggable="col.key !== 'Completed'"
                class="relative rounded-xl border border-outline-gray-2 bg-surface-base p-4 transition-[border-color,opacity]"
                :class="{
                  'opacity-50': draggingTask === task.name,
                  'cursor-grab hover:border-outline-gray-4 active:cursor-grabbing':
                    col.key !== 'Completed',
                }"
                @dragstart="onDragStart($event, task)"
                @dragend="onDragEnd"
                @dragover.prevent="onCardDragOver($event, task)"
              >
                <div
                  v-if="dropTarget?.name === task.name"
                  class="pointer-events-none absolute inset-x-1 h-0.5 rounded-full bg-brand"
                  :class="dropTarget.above ? '-top-1.5' : '-bottom-1.5'"
                  aria-hidden="true"
                />

                <div class="flex items-start gap-2">
                  <LucideGripVertical
                    v-if="col.key !== 'Completed'"
                    class="-ml-1 mt-0.5 size-4 shrink-0 text-ink-gray-4"
                    aria-hidden="true"
                  />
                  <LucideCircleCheck
                    v-else
                    class="mt-0.5 size-4 shrink-0 text-success"
                    aria-hidden="true"
                  />
                  <!-- a click (not a drag) on the title opens Edit -->
                  <button
                    v-if="canEdit(task)"
                    type="button"
                    class="min-w-0 flex-1 rounded text-left text-[13px] font-medium leading-snug underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-4"
                    :class="
                      col.key === 'Completed'
                        ? 'text-ink-gray-5 line-through'
                        : 'text-ink-gray-9'
                    "
                    :aria-label="__('Edit {0}', task.subject)"
                    @click.stop="editingTask = task"
                  >
                    {{ task.subject }}
                  </button>
                  <span
                    v-else
                    class="min-w-0 flex-1 text-[13px] font-medium leading-snug"
                    :class="
                      col.key === 'Completed'
                        ? 'text-ink-gray-5 line-through'
                        : 'text-ink-gray-9'
                    "
                  >
                    {{ task.subject }}
                  </span>
                  <template v-if="task.is_key">
                    <LucideStar
                      class="mt-0.5 size-3.5 shrink-0 fill-current text-warning"
                      aria-hidden="true"
                    />
                    <span class="sr-only">{{ __("Key task") }}</span>
                  </template>
                  <MilestoneMark v-if="task.is_milestone" class="mt-0.5" />
                  <Dropdown :options="cardActions(task)" align="end">
                    <Button
                      variant="ghost"
                      size="sm"
                      class="-mr-1 -mt-0.5 shrink-0"
                      :aria-label="__('Actions for {0}', task.subject)"
                    >
                      <template #icon>
                        <LucideMoreHorizontal
                          class="size-4"
                          aria-hidden="true"
                        />
                      </template>
                    </Button>
                  </Dropdown>
                </div>

                <p
                  v-if="!projectId && task.project"
                  class="mt-1 truncate pl-5 text-xs font-medium text-ink-gray-7"
                >
                  {{ task.project_name || task.project }}
                </p>
                <p
                  v-if="createdByName(task, true) || assignedByName(task)"
                  class="mt-1 truncate pl-5 text-xs text-ink-gray-6"
                >
                  <template v-if="createdByName(task, true)">
                    {{ __("Created by {0}", createdByName(task, true)) }}
                  </template>
                  <span
                    v-if="createdByName(task, true) && assignedByName(task)"
                    aria-hidden="true"
                  >
                    ·
                  </span>
                  <template v-if="assignedByName(task)">
                    {{ __("Assigned by {0}", assignedByName(task)) }}
                  </template>
                </p>

                <div
                  v-if="task.blocked && col.key !== 'Completed'"
                  class="mt-2 flex min-w-0"
                >
                  <WaitingOn :subject="task.depends_on_subject" />
                </div>

                <template v-if="isOnHold(task)">
                  <div
                    class="mt-2 flex items-center gap-2 rounded-md bg-warning-soft py-1 pl-2 pr-1 text-warning"
                  >
                    <LucidePause class="size-3.5 shrink-0" aria-hidden="true" />
                    <span class="sr-only">{{ __("On hold:") }}</span>
                    <span class="min-w-0 truncate text-xs font-medium">{{
                      __(task.hold_reason || "On hold")
                    }}</span>
                    <span
                      class="shrink-0 font-mono text-xs tabular-nums"
                      :aria-label="holdDurationLabel(holdDays(task))"
                      :title="holdDurationLabel(holdDays(task))"
                    >
                      {{ __("{0}d", String(holdDays(task))) }}
                    </span>
                    <button
                      type="button"
                      class="touch-target ml-auto flex size-6 shrink-0 items-center justify-center rounded transition-colors hover:bg-surface-base focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-4"
                      :aria-label="__('Resume {0}', task.subject)"
                      :title="__('Resume')"
                      @click.stop="resumingTask = task"
                    >
                      <LucidePlay class="size-3.5" aria-hidden="true" />
                    </button>
                  </div>
                  <HoldNote
                    :note="task.hold_note"
                    :by-name="task.hold_by_name"
                    class="mt-1 pl-2"
                  />
                </template>

                <!-- Timer -->
                <div
                  v-else-if="
                    timers[task.name]?.running && !timers[task.name]?.paused
                  "
                  class="mt-2 flex items-center gap-2 rounded-md bg-success-soft py-1 pl-2 pr-1 text-success"
                >
                  <span
                    class="size-1.5 animate-pulse rounded-full bg-success"
                    aria-hidden="true"
                  />
                  <span class="text-xs font-medium">{{ __("Tracking") }}</span>
                  <span class="font-mono text-xs tabular-nums">{{
                    formatElapsed(timers[task.name].elapsed)
                  }}</span>
                  <button
                    type="button"
                    class="touch-target ml-auto flex size-6 items-center justify-center rounded transition-colors hover:bg-surface-base focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-4 disabled:opacity-50"
                    :aria-label="__('Pause the timer on {0}', task.subject)"
                    :disabled="savingTimer === task.name"
                    @click.stop="togglePause(task)"
                  >
                    <LucidePause class="size-3.5" aria-hidden="true" />
                  </button>
                </div>
                <div
                  v-else-if="timers[task.name]?.paused"
                  class="mt-2 flex items-center gap-2 rounded-md bg-warning-soft py-1 pl-2 pr-1 text-warning"
                >
                  <LucideCirclePause class="size-3.5" aria-hidden="true" />
                  <span class="text-xs font-medium">{{ __("Paused") }}</span>
                  <span class="font-mono text-xs tabular-nums">{{
                    formatElapsed(timers[task.name].elapsed)
                  }}</span>
                  <button
                    type="button"
                    class="touch-target ml-auto flex size-6 items-center justify-center rounded transition-colors hover:bg-surface-base focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-4 disabled:opacity-50"
                    :aria-label="__('Resume the timer on {0}', task.subject)"
                    :disabled="savingTimer === task.name"
                    @click.stop="togglePause(task)"
                  >
                    <LucidePlay class="size-3.5" aria-hidden="true" />
                  </button>
                </div>

                <div class="mt-3 flex items-center gap-2">
                  <span
                    v-if="task.category"
                    class="truncate rounded-full bg-surface-gray-2 px-2 py-0.5 text-xs font-medium text-ink-gray-7"
                  >
                    {{ task.category }}
                  </span>
                  <span
                    v-if="task.due_date"
                    class="flex shrink-0 items-center gap-1 text-xs tabular-nums"
                    :class="
                      isOverdue(task)
                        ? 'font-medium text-danger'
                        : 'text-ink-gray-5'
                    "
                  >
                    <component
                      :is="isOverdue(task) ? LucideAlarmClock : LucideCalendar"
                      class="size-3.5"
                      aria-hidden="true"
                    />
                    {{ shortDate(task.due_date) }}
                    <span v-if="isOverdue(task)">· {{ __("Overdue") }}</span>
                  </span>
                  <span
                    v-else-if="isOverdue(task)"
                    class="flex shrink-0 items-center gap-1 text-xs font-medium text-danger"
                  >
                    <LucideAlarmClock class="size-3.5" aria-hidden="true" />
                    {{ __("Overdue") }}
                  </span>
                  <SlipBadge
                    v-if="task.slip_count && !isClosed(task)"
                    :count="task.slip_count"
                  />
                  <EscalationBadge
                    v-if="!isClosed(task)"
                    :level="task.escalation_level"
                  />
                  <PullRequestChip
                    v-if="task.pull_request"
                    :pr="task.pull_request"
                  />
                  <span
                    v-if="task.attachment_count"
                    class="flex shrink-0 items-center gap-1 text-xs tabular-nums text-ink-gray-5"
                    :title="__('Attachments')"
                  >
                    <LucidePaperclip class="size-3.5" aria-hidden="true" />
                    <span class="sr-only">{{ __("Attachments") }}:</span>
                    {{ task.attachment_count }}
                  </span>
                  <div class="ml-auto flex shrink-0 items-center gap-1.5">
                    <component
                      :is="priorityIcon(task.priority)"
                      class="size-4"
                      :class="
                        task.priority === 'Urgent'
                          ? 'text-danger'
                          : 'text-ink-gray-5'
                      "
                      role="img"
                      :aria-label="
                        __('{0} priority', __(task.priority || 'Low'))
                      "
                    />
                    <span
                      v-if="task.assigned_to"
                      class="flex min-w-0 items-center gap-1.5"
                      :title="task.assigned_to"
                    >
                      <PersonAvatar
                        :name="task.assigned_to_name || task.assigned_to"
                      />
                      <!-- the visible name is what screen readers announce -->
                      <span
                        class="max-w-[9rem] truncate text-xs text-ink-gray-7"
                        ><span class="sr-only">{{ __("Assigned to") }} </span
                        >{{ task.assigned_to_name || task.assigned_to }}</span
                      >
                    </span>
                  </div>
                </div>

                <div
                  v-if="canCoordinate && isPendingReview(task)"
                  class="mt-3 flex items-center justify-end gap-1.5 border-t border-outline-gray-1 pt-3"
                >
                  <Button
                    size="sm"
                    variant="ghost"
                    :label="__('Send back')"
                    @click.stop="sendingBackTask = task"
                  >
                    <template #prefix>
                      <LucideUndo2 class="size-3.5" aria-hidden="true" />
                    </template>
                  </Button>
                  <Button
                    size="sm"
                    variant="subtle"
                    :label="__('Approve')"
                    :loading="
                      approveResource.loading &&
                      approveResource.params?.task === task.name
                    "
                    @click.stop="approve(task)"
                  >
                    <template #prefix>
                      <LucideCheckCheck class="size-3.5" aria-hidden="true" />
                    </template>
                  </Button>
                </div>
              </article>
            </div>
          </section>
        </div>
      </div>
    </div>

    <NewTaskDialog
      v-if="!projectId"
      v-model:open="showNewTask"
      @created="kanban.reload()"
    />
    <HoldTaskDialog v-model:task="holdingTask" @held="onHoldChanged" />
    <ResumeTaskDialog v-model:task="resumingTask" @resumed="onHoldChanged" />
    <RequestHelpDialog
      v-model:task="helpingTask"
      :project-id="projectId || helpingTask?.project || ''"
      @requested="kanban.reload()"
    />
    <HandOverTaskDialog
      v-model:task="handingOverTask"
      :project-id="projectId || handingOverTask?.project || ''"
      @handed-over="kanban.reload()"
    />
    <EditTaskDialog
      v-model:task="editingTask"
      :project-id="projectId || editingTask?.project || ''"
      :phases="phasesOf(editingTask?.project)"
      @saved="kanban.reload()"
      @plan="(t) => (planningTask = t as Task)"
    />
    <TaskPlanDialog
      v-model:task="planningTask"
      :project-id="projectId || planningTask?.project || ''"
      @saved="kanban.reload()"
    />
    <SendBackTaskDialog
      v-model:task="sendingBackTask"
      @sent="kanban.reload()"
    />
    <MoveTaskDialog v-model:task="movingTask" @moved="kanban.reload()" />
    <RecurringTaskDialog
      v-if="canManage"
      :open="!!recurringFrom"
      :project-id="projectId"
      :from-task="recurringFrom?.name"
      @update:open="(v: boolean) => !v && (recurringFrom = null)"
    />

    <TaskDetailDialog
      v-model:task="detailTask"
      :mine="!!detailTask?.assignees?.includes(authStore.userId)"
      @changed="kanban.reload()"
    />
    <CompleteTaskDialog
      v-model:task="completingTask"
      :tracked-hours="completingTrackedHours"
      :for-review="completingForReview"
      :partial="completingPartly"
      @completed="onCompleted"
      @logged="onCompleted"
      @attachments-changed="kanban.reload()"
    />
  </div>
</template>

<script setup lang="ts">
import { useCopilotChanges } from "@/composables/copilotChanges";
import { errorText } from "@/utils";
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { useLocalStorage } from "@vueuse/core";
import {
  Button,
  Dropdown,
  TextInput,
  call,
  createResource,
  toast,
} from "frappe-ui";
import { computed, onUnmounted, ref, watch } from "vue";
import LucideAlarmClock from "~icons/lucide/alarm-clock";
import LucideArrowRight from "~icons/lucide/arrow-right";
import LucideArrowRightLeft from "~icons/lucide/arrow-right-left";
import LucideCalendar from "~icons/lucide/calendar";
import LucideCalendarClock from "~icons/lucide/calendar-clock";
import LucideCheckCheck from "~icons/lucide/check-check";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideCircleDashed from "~icons/lucide/circle-dashed";
import LucideCirclePause from "~icons/lucide/circle-pause";
import LucideFolderInput from "~icons/lucide/folder-input";
import LucideGripHorizontal from "~icons/lucide/grip-horizontal";
import LucideGripVertical from "~icons/lucide/grip-vertical";
import LucidePaperclip from "~icons/lucide/paperclip";
import LucideInfo from "~icons/lucide/info";
import LucideMoreHorizontal from "~icons/lucide/more-horizontal";
import LucidePause from "~icons/lucide/pause";
import LucidePanelRight from "~icons/lucide/panel-right";
import LucidePencil from "~icons/lucide/pencil";
import LucidePlay from "~icons/lucide/play";
import LucidePlus from "~icons/lucide/plus";
import LucideRefreshCw from "~icons/lucide/refresh-cw";
import LucideRepeat from "~icons/lucide/repeat";
import LucideSearch from "~icons/lucide/search";
import LucideStar from "~icons/lucide/star";
import LucideUndo2 from "~icons/lucide/undo-2";
import LucideUserPlus from "~icons/lucide/user-plus";
import LucideX from "~icons/lucide/x";
import CompleteTaskDialog from "./components/CompleteTaskDialog.vue";
import DayProgress from "./components/DayProgress.vue";
import EditTaskDialog from "./components/EditTaskDialog.vue";
import HandOverTaskDialog from "./components/HandOverTaskDialog.vue";
import HoldNote from "./components/HoldNote.vue";
import HoldTaskDialog from "./components/HoldTaskDialog.vue";
import MilestoneMark from "./components/MilestoneMark.vue";
import MoveTaskDialog from "./components/MoveTaskDialog.vue";
import NewTaskDialog from "./components/NewTaskDialog.vue";
import LayoutHeader from "@/components/LayoutHeader.vue";
import PersonAvatar from "@/components/PersonAvatar.vue";
import ProjectNav from "./components/ProjectNav.vue";
import RecurringTaskDialog from "./components/RecurringTaskDialog.vue";
import RequestHelpDialog from "./components/RequestHelpDialog.vue";
import ResumeTaskDialog from "./components/ResumeTaskDialog.vue";
import PullRequestChip from "./components/PullRequestChip.vue";
import SendBackTaskDialog from "./components/SendBackTaskDialog.vue";
import SlipBadge from "./components/SlipBadge.vue";
import EscalationBadge from "@/components/EscalationBadge.vue";
import TaskDetailDialog from "./components/TaskDetailDialog.vue";
import TaskPlanDialog from "./components/TaskPlanDialog.vue";
import TaskyState from "@/components/TaskyState.vue";
import WaitingOn from "./components/WaitingOn.vue";
import type { TaskPullRequest } from "./pullRequestMeta";
import {
  ON_HOLD,
  assignedByName,
  createdByName,
  blockedMessage,
  blocksMove,
  formatElapsed,
  holdDays,
  holdDurationLabel,
  isClosed,
  isOnHold,
  isOverdue,
  isPendingReview,
  loadErrorMessage,
  priorityIcon,
  shortDate,
  taskStatusMeta,
  taskTimer,
  type TaskTimer,
} from "./taskMeta";
import { useApproveTask } from "./useApproveTask";

// no project: the current user's own tasks across every project (sidebar's Board)
const props = defineProps<{ projectId?: string }>();

// each column's colour: a dot by its name and its icon in the empty drop zone; the
// status name is always beside it (full class strings, so Tailwind finds them)
const COLUMN_TONES: Record<string, { dot: string; icon: string }> = {
  Open: { dot: "bg-surface-gray-6", icon: "text-ink-gray-4" },
  Working: { dot: "bg-info", icon: "text-info" },
  "Pending Review": { dot: "bg-violet", icon: "text-violet" },
  [ON_HOLD]: { dot: "bg-hot-fill", icon: "text-hot-fill" },
  Completed: { dot: "bg-success", icon: "text-success" },
};
function columnTone(key: string) {
  return COLUMN_TONES[key] ?? COLUMN_TONES.Open;
}

const dayProgress = ref<InstanceType<typeof DayProgress> | null>(null);
const nav = ref<InstanceType<typeof ProjectNav> | null>(null);
const canManage = computed(() => !!nav.value?.canManage);
const canCoordinate = computed(() => !!nav.value?.canCoordinate);
const authStore = useAuthStore();

const columnList = [
  { key: "Open" },
  { key: "Working" },
  { key: "Pending Review" },
  { key: ON_HOLD },
  { key: "Completed" },
  { key: "Cancelled" },
];
const columnKeys = columnList.map((c) => c.key);

// each person drags the columns into their own order, kept in this browser for every board;
// a status the saved order doesn't know yet joins at its usual place, at the end
const savedColumnOrder = useLocalStorage<string[]>(
  `hd-board-columns:${authStore.userId}`,
  []
);
const orderedColumns = computed(() => {
  const saved = savedColumnOrder.value.filter((k) => columnKeys.includes(k));
  return [...saved, ...columnKeys.filter((k) => !saved.includes(k))];
});
const COLUMN_DRAG = "application/x-board-column";
const draggingColumn = ref<string | null>(null);
const columnDrop = ref<{ key: string; before: boolean } | null>(null);
const columnTasks = ref<Record<string, Task[]>>({});
const draggingTask = ref<string | null>(null);
const dragOverCol = ref<string | null>(null);
const dropTarget = ref<{ name: string; above: boolean } | null>(null);

interface Task {
  name: string;
  subject: string;
  /** hours over the estimate waiting for the project's manager or lead */
  extra_hours?: number;
  category?: string;
  phase?: string;
  status: string;
  priority?: string;
  assigned_to?: string;
  assigned_to_name?: string;
  assignees?: string[];
  assigned_by?: string | null;
  assigned_by_name?: string | null;
  created_by?: string | null;
  created_by_name?: string | null;
  can_move?: boolean;
  custom_recurring_task?: string | null;
  content_post?: string | null;
  project?: string;
  project_name?: string | null;
  due_date?: string;
  estimated_hours?: number;
  custom_timer_start?: string;
  custom_timer_elapsed?: number;
  is_key?: boolean;
  hold_reason?: string | null;
  hold_note?: string | null;
  hold_since?: string | null;
  hold_by_name?: string | null;
  is_milestone?: boolean;
  slip_count?: number;
  escalation_level?: number;
  depends_on_task?: string | null;
  depends_on_subject?: string | null;
  blocked?: boolean;
  pull_request?: TaskPullRequest | null;
  attachment_count?: number;
}

const kanban = createResource({
  url: "helpdesk.tasky.api.get_kanban_tasks",
  makeParams: () => ({ project: props.projectId }),
  onSuccess(d: any) {
    columnTasks.value = d.columns ?? {};
    restoreTimers(d.columns);
    // a completed task or a paused timer changes today's hours too
    dayProgress.value?.reload();
  },
  onError() {},
});

// Moves are applied optimistically; on failure, reload so the board matches the server again.
const moveTaskApi = createResource({
  url: "helpdesk.tasky.api.move_task",
  onSuccess(data: { status?: string }) {
    // the server can store a different status (e.g. review before done)
    if (data?.status && data.status !== moveTaskApi.params?.new_status)
      kanban.reload();
  },
  onError(e: any) {
    toast.error(errorText(e, __("Couldn't move the task.")));
    kanban.reload();
  },
});

const holdingTask = ref<Task | null>(null);
const resumingTask = ref<Task | null>(null);
const planningTask = ref<Task | null>(null);
const editingTask = ref<Task | null>(null);
const sendingBackTask = ref<Task | null>(null);
const helpingTask = ref<Task | null>(null);
const handingOverTask = ref<Task | null>(null);
const movingTask = ref<Task | null>(null);
const recurringFrom = ref<Task | null>(null);
const detailTask = ref<Task | null>(null);

const { approve, resource: approveResource } = useApproveTask(
  () => kanban.reload(),
  // hours over the estimate are decided in the task, where their reason shows
  { review: (task) => (detailTask.value = task as Task) }
);

// the assignee may edit the description; leads, managers and coordinators everything
function canEdit(task: Task) {
  return canCoordinate.value || !!task.assignees?.includes(authStore.userId);
}

function cardActions(task: Task) {
  const actions: Record<string, any>[] = [
    {
      label: __("Details"),
      icon: LucidePanelRight,
      onClick: () => (detailTask.value = task),
    },
  ];
  if (canEdit(task))
    actions.push({
      label: __("Edit"),
      icon: LucidePencil,
      onClick: () => (editingTask.value = task),
    });
  // the menu's way to move a card, as dropping it on a column does (a far column, such as
  // Cancelled, is hard to drag to); a completed card doesn't move, as when dragged
  if (task.status !== "Completed")
    actions.push({
      label: __("Move to"),
      icon: LucideArrowRightLeft,
      submenu: orderedColumns.value
        .filter((key) => key !== task.status)
        .flatMap((key) => {
          const move = {
            label: __(taskStatusMeta(key).label),
            icon: taskStatusMeta(key).icon,
            onClick: () => changeStatus(task, key),
          };
          // part of the work done: its hours go to the timesheet, the card stays put
          if (key !== "Completed" || task.status === "Cancelled") return [move];
          return [
            move,
            {
              label: __("Partly completed"),
              icon: LucideCircleDashed,
              onClick: () => logPartialWork(task),
            },
          ];
        }),
    });
  if (canEdit(task) && !isClosed(task)) {
    // a task waits on one other task, so asking for help needs it free
    if (!task.blocked)
      actions.push({
        label: __("Ask a teammate for help"),
        icon: LucideUserPlus,
        onClick: () => (helpingTask.value = task),
      });
    actions.push({
      label: __("Hand over"),
      icon: LucideArrowRight,
      onClick: () => (handingOverTask.value = task),
    });
  }
  // whoever assigned it, or the project's manager or lead (the server decides)
  if (task.can_move)
    actions.push({
      label: __("Move to project…"),
      icon: LucideFolderInput,
      onClick: () => (movingTask.value = task),
    });
  if (!canCoordinate.value) return actions;
  // a task a schedule created already repeats; schedules are the managers' and lead's
  if (canManage.value && !task.custom_recurring_task)
    actions.push({
      label: __("Make recurring…"),
      icon: LucideRepeat,
      onClick: () => (recurringFrom.value = task),
    });
  if (isClosed(task)) return actions;
  actions.push({
    label: __("Plan"),
    icon: LucideCalendarClock,
    onClick: () => (planningTask.value = task),
  });
  if (isPendingReview(task)) {
    actions.push(
      {
        label: __("Approve"),
        icon: LucideCheckCheck,
        onClick: () => approve(task),
      },
      {
        label: __("Send back"),
        icon: LucideUndo2,
        onClick: () => (sendingBackTask.value = task),
      }
    );
  }
  return actions;
}

// Holding stops the server timer and resuming may start it or move the due date,
// so drop local timer state and take the server's view.
function onHoldChanged(task: { name: string }) {
  delete timers.value[task.name];
  kanban.reload();
}

const totalTasks = computed(() =>
  Object.values(columnTasks.value).reduce(
    (n, list) => n + (list?.length ?? 0),
    0
  )
);

const search = ref("");
// nothing to search on an empty board; there while it loads, so the row doesn't jump
const showSearch = computed(
  () => totalTasks.value > 0 || (!kanban.data && !kanban.error)
);
const searchWords = computed(() =>
  search.value.toLowerCase().split(/\s+/).filter(Boolean)
);

// every word has to match something, so "priya urgent" narrows to both; the card names only
// the first assignee, so the others are found by their email's name
function matchesSearch(task: Task) {
  const text = [
    task.name,
    task.subject,
    task.project_name || task.project,
    task.assigned_to_name,
    ...(task.assignees ?? []).map((user) => user.split("@")[0]),
    task.category,
    task.phase,
    task.priority,
  ]
    .join(" ")
    .toLowerCase();
  return searchWords.value.every((word) => text.includes(word));
}

// what the columns show; moves still work on columnTasks, the whole board
const shownTasks = computed<Record<string, Task[]>>(() =>
  Object.fromEntries(
    Object.entries(columnTasks.value).map(([key, list]) => [
      key,
      list.filter(matchesSearch),
    ])
  )
);
const shownCount = computed(
  () => Object.values(shownTasks.value).flat().length
);

const phaseNames = computed(() => phasesOf(props.projectId));

// phases already used in a project, offered when editing one of its tasks
function phasesOf(project?: string) {
  return Object.values(columnTasks.value)
    .flat()
    .filter((t) => !project || !t.project || t.project === project)
    .map((t) => t.phase || "")
    .filter(Boolean);
}

const showNewTask = ref(false);

const completingTask = ref<Task | null>(null);
// dropped on In review, so it waits there for the lead whatever the project's setting
const completingForReview = ref(false);
// "Partly completed": only the hours so far are logged, and the task keeps its column
const completingPartly = ref(false);

function logPartialWork(task: Task) {
  completingForReview.value = false;
  completingPartly.value = true;
  completingTask.value = task;
}
// what the card's timer shows, so the dialog offers the same hours
const completingTrackedHours = computed(() => {
  const timer = completingTask.value && timers.value[completingTask.value.name];
  return timer ? timer.elapsed / 3600 : null;
});

const timers = ref<Record<string, TaskTimer>>({});
let tickInterval: ReturnType<typeof setInterval> | null = null;

(function startTick() {
  tickInterval = setInterval(() => {
    for (const k of Object.keys(timers.value)) {
      if (timers.value[k]?.running && !timers.value[k]?.paused) {
        timers.value[k].elapsed += 1;
      }
    }
  }, 1000);
})();
onUnmounted(() => {
  if (tickInterval) clearInterval(tickInterval);
  stopEdgeScroll();
});

watch(
  () => props.projectId,
  () => {
    search.value = "";
    kanban.reload();
  },
  { immediate: true }
);

// The server is the one record of every timer: each load replaces the local state,
// so a timer paused on the server can't come back running from a stale copy.
function restoreTimers(cols: Record<string, Task[]>) {
  const next: Record<string, TaskTimer> = {};
  for (const task of Object.values(cols ?? {}).flat()) {
    const timer = taskTimer(task);
    if (timer) next[task.name] = timer;
  }
  timers.value = next;
}

const PAUSE_STATUSES = ["Open", "Pending Review"];

function startOrResumeTimer(task: Task) {
  const existing = timers.value[task.name];
  if (existing && existing.paused) {
    existing.paused = false;
    existing.running = true;
  } else if (existing && existing.running) {
    return;
  } else {
    timers.value[task.name] = { running: true, paused: false, elapsed: 0 };
  }
}

function pauseTimer(task: Task) {
  const t = timers.value[task.name];
  if (t) {
    t.paused = true;
    t.running = false;
  }
}

function finalizeTimer(task: Task): number {
  const t = timers.value[task.name];
  if (!t) return 0;
  const hours = t.elapsed / 3600;
  delete timers.value[task.name];
  return Math.round(hours * 100) / 100;
}

const savingTimer = ref<string | null>(null);

// Pause and resume are saved on the server, which keeps the task in progress;
// resuming a task that has left In progress moves it back there, like a drop.
async function togglePause(task: Task) {
  const t = timers.value[task.name];
  if (!t || savingTimer.value) return;
  if (t.paused && task.status !== "Working") {
    changeStatus(task, "Working");
    return;
  }
  const pausing = !t.paused;
  savingTimer.value = task.name;
  if (pausing) pauseTimer(task);
  else startOrResumeTimer(task);
  try {
    await call(
      pausing
        ? "helpdesk.tasky.api.stop_timer"
        : "helpdesk.tasky.api.start_timer",
      { task: task.name }
    );
  } catch (e) {
    toast.error(
      errorText(
        e,
        pausing
          ? __("Couldn't pause the timer.")
          : __("Couldn't resume the timer.")
      )
    );
  } finally {
    savingTimer.value = null;
    kanban.reload();
  }
}

function onDragStart(e: DragEvent, task: Task) {
  if (task.status === "Completed") {
    e.preventDefault();
    return;
  }
  draggingTask.value = task.name;
  if (e.dataTransfer) e.dataTransfer.effectAllowed = "move";
  e.dataTransfer?.setData("application/x-task-name", task.name);
}
// a task or column dragged near the board's left or right edge scrolls it, faster the
// closer it gets, so a column off screen (e.g. Completed) is reached in one drag
const board = ref<HTMLElement | null>(null);
const EDGE = 96;
let edgeSpeed = 0;
let edgeFrame = 0;

function scrollNearEdge(e: DragEvent) {
  const rect = board.value?.getBoundingClientRect();
  if (!rect) return;
  const fromLeft = e.clientX - rect.left;
  const fromRight = rect.right - e.clientX;
  edgeSpeed =
    fromRight < EDGE
      ? Math.ceil((EDGE - fromRight) / 4)
      : fromLeft < EDGE
      ? -Math.ceil((EDGE - fromLeft) / 4)
      : 0;
  if (edgeSpeed && !edgeFrame)
    edgeFrame = requestAnimationFrame(stepEdgeScroll);
}

function stepEdgeScroll() {
  edgeFrame = 0;
  if (!edgeSpeed || !board.value) return;
  board.value.scrollLeft += edgeSpeed;
  edgeFrame = requestAnimationFrame(stepEdgeScroll);
}

function stopEdgeScroll() {
  edgeSpeed = 0;
  cancelAnimationFrame(edgeFrame);
  edgeFrame = 0;
}

function onBoardDragLeave(e: DragEvent) {
  if (!board.value?.contains(e.relatedTarget as Node | null)) stopEdgeScroll();
}

function onDragEnd() {
  stopEdgeScroll();
  draggingTask.value = null;
  dropTarget.value = null;
  dragOverCol.value = null;
}

// dragleave also fires when moving onto a child card; only clear when the pointer leaves the column
function onColumnDragLeave(e: DragEvent) {
  const column = e.currentTarget as HTMLElement;
  if (!column.contains(e.relatedTarget as Node | null))
    dragOverCol.value = null;
}

function onColumnDragStart(e: DragEvent, key: string) {
  draggingColumn.value = key;
  if (e.dataTransfer) e.dataTransfer.effectAllowed = "move";
  e.dataTransfer?.setData(COLUMN_DRAG, key);
}
function onColumnDragEnd() {
  stopEdgeScroll();
  draggingColumn.value = null;
  columnDrop.value = null;
}

function onColumnDragOver(e: DragEvent, key: string) {
  if (!draggingColumn.value) {
    dragOverCol.value = key;
    return;
  }
  const rect = (e.currentTarget as HTMLElement).getBoundingClientRect();
  columnDrop.value = { key, before: e.clientX < rect.left + rect.width / 2 };
}

function onColumnDrop(e: DragEvent, key: string) {
  dragOverCol.value = null;
  const moved = e.dataTransfer?.getData(COLUMN_DRAG);
  if (!moved) {
    onDrop(e, key);
    return;
  }
  // dropped back on itself: nothing moves (the target would be gone from the order)
  if (moved === key) {
    onColumnDragEnd();
    return;
  }
  const order = orderedColumns.value.filter((k) => k !== moved);
  const at = order.indexOf(key) + (columnDrop.value?.before === false ? 1 : 0);
  order.splice(at, 0, moved);
  savedColumnOrder.value = order;
  onColumnDragEnd();
}

/** The keyboard's way: arrow left or right moves the column one place. */
function stepColumn(key: string, step: number) {
  const order = [...orderedColumns.value];
  const from = order.indexOf(key);
  const to = from + step;
  if (to < 0 || to >= order.length) return;
  [order[from], order[to]] = [order[to], order[from]];
  savedColumnOrder.value = order;
}

function onCardDragOver(e: DragEvent, task: Task) {
  if (draggingColumn.value) return;
  const rect = (e.currentTarget as HTMLElement).getBoundingClientRect();
  const above = e.clientY < rect.top + rect.height / 2;
  dropTarget.value = { name: task.name, above };
}

function onDrop(e: DragEvent, newStatus: string) {
  dragOverCol.value = null;
  const taskName = e.dataTransfer?.getData("application/x-task-name");
  if (!taskName) return;
  let task: Task | undefined;
  for (const col of columnKeys) {
    const arr = columnTasks.value[col];
    if (!arr) continue;
    task = arr.find((t) => t.name === taskName);
    if (task) break;
  }
  if (task) changeStatus(task, newStatus);
}

function changeStatus(task: Task, newStatus: string) {
  if (task.status === newStatus || task.status === "Completed") return;

  // the server refuses these moves while the dependency is open; don't move the card at all
  if (blocksMove(task, newStatus)) {
    dropTarget.value = null;
    toast.error(blockedMessage(task));
    return;
  }

  // a hold needs a reason, so the move happens only once the dialog is submitted
  if (newStatus === ON_HOLD) {
    dropTarget.value = null;
    if (task.status === "Cancelled") {
      toast.error(__("Cancelled tasks can't be put on hold."));
      return;
    }
    holdingTask.value = task;
    return;
  }

  const fromWorking = task.status === "Working";
  const toWorking = newStatus === "Working";
  const fromHold = isOnHold(task);
  const movesDueDate = fromHold && !!task.due_date && holdDays(task) > 0;

  let targetIdx = -1;
  if (dropTarget.value && columnTasks.value[newStatus]) {
    const arr = columnTasks.value[newStatus];
    const targetTask = arr.find((t) => t.name === dropTarget.value!.name);
    if (targetTask) {
      targetIdx = arr.indexOf(targetTask);
      if (!dropTarget.value.above) targetIdx++;
    }
  }

  // completing records the time worked, so it happens once the dialog is submitted
  // (Completed also goes to review when the project wants one); a lead dropping a
  // reviewed task on Completed signs it off instead
  if (newStatus === "Pending Review") {
    dropTarget.value = null;
    completingForReview.value = true;
    completingPartly.value = false;
    completingTask.value = task;
    return;
  }
  if (newStatus === "Completed") {
    dropTarget.value = null;
    if (isPendingReview(task) && canCoordinate.value) approve(task);
    else {
      completingForReview.value = false;
      completingPartly.value = false;
      completingTask.value = task;
    }
    return;
  }

  moveToColumn(task, newStatus, targetIdx);

  if (fromHold) {
    const name = task.name;
    moveTaskApi.submit(
      { task: name, new_status: newStatus },
      {
        onSuccess() {
          toast.success(
            movesDueDate
              ? __("Task resumed. The days on hold were added to its due date.")
              : __("Task resumed")
          );
          onHoldChanged({ name });
        },
      }
    );
    dropTarget.value = null;
    return;
  }

  if (toWorking) {
    startOrResumeTimer(task);
  } else if (fromWorking) {
    if (PAUSE_STATUSES.includes(newStatus)) {
      pauseTimer(task);
    } else {
      finalizeTimer(task);
    }
  }

  moveTaskApi.submit({ task: task.name, new_status: newStatus });
  dropTarget.value = null;
}

// the server stopped the timer and may have sent the task for review
function onCompleted(task: { name: string }) {
  delete timers.value[task.name];
  kanban.reload();
}

function moveToColumn(task: Task, newStatus: string, insertAt: number = -1) {
  const arr = columnTasks.value[task.status];
  if (arr) {
    const idx = arr.indexOf(task);
    if (idx !== -1) arr.splice(idx, 1);
  }
  task.status = newStatus;
  if (!columnTasks.value[newStatus]) columnTasks.value[newStatus] = [];
  if (insertAt >= 0) {
    columnTasks.value[newStatus].splice(insertAt, 0, task);
  } else {
    columnTasks.value[newStatus].push(task);
  }
}

// a Yes in the Copilot panel made or changed something
useCopilotChanges(() => kanban.reload());
</script>
