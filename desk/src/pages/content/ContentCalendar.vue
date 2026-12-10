<template>
  <div class="flex h-full flex-col">
    <LayoutHeader
      :title="__('Content Calendar')"
      :subtitle="__('Plan, make and post every client\'s content, day by day.')"
    >
      <template #right-header>
        <Button
          size="md"
          :title="__('Send portal email')"
          @click="shareOpen = true"
        >
          <template #prefix>
            <LucideMail class="size-[18px]" aria-hidden="true" />
          </template>
          <span class="sr-only lg:not-sr-only">{{
            __("Send portal email")
          }}</span>
        </Button>
        <Button
          v-if="auth.isAdmin || auth.isManager || auth.isProjectManager"
          size="md"
          :route="{ name: 'ContentPlans' }"
          :title="__('Monthly plans')"
        >
          <template #prefix>
            <LucideCalendarSync class="size-[18px]" aria-hidden="true" />
          </template>
          <span class="sr-only lg:not-sr-only">{{ __("Monthly plans") }}</span>
        </Button>
        <Button
          size="md"
          :route="{ name: 'ContentReport' }"
          :title="__('Delivery report')"
        >
          <template #prefix>
            <LucideChartColumn class="size-[18px]" aria-hidden="true" />
          </template>
          <span class="sr-only lg:not-sr-only">{{
            __("Delivery report")
          }}</span>
        </Button>
        <Button
          size="md"
          :route="{ name: 'ContentClientReport' }"
          :title="__('Client report')"
        >
          <template #prefix>
            <LucideRadio class="size-[18px]" aria-hidden="true" />
          </template>
          <span class="sr-only lg:not-sr-only">{{ __("Client report") }}</span>
        </Button>
        <Button
          v-if="auth.canEditContent"
          variant="solid"
          size="md"
          @click="openAdd()"
        >
          <template #prefix>
            <LucidePlus class="size-[18px]" aria-hidden="true" />
          </template>
          <span class="sr-only sm:not-sr-only">{{ __("Add entry") }}</span>
        </Button>
      </template>
    </LayoutHeader>

    <div class="px-4 pt-5 md:px-8">
      <div
        class="flex flex-wrap items-center gap-2.5 rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-4 md:px-4"
      >
        <Link
          v-model="filters.customer"
          doctype="HD Customer"
          class="w-full sm:w-auto"
          :placeholder="__('All customers')"
        >
          <template #target="{ togglePopover }">
            <button
              type="button"
              :class="[CONTROL, 'w-full sm:w-auto']"
              aria-haspopup="listbox"
              :aria-label="
                __('Customer: {0}', filters.customer || __('All customers'))
              "
              @click="togglePopover()"
            >
              <span :class="CONTROL_TILE" aria-hidden="true">
                <LucideBuilding2 class="size-3.5" />
              </span>
              <span
                class="min-w-0 flex-1 truncate text-left"
                :class="
                  filters.customer ? 'text-ink-gray-9' : 'text-ink-gray-6'
                "
                >{{ filters.customer || __("All customers") }}</span
              >
              <LucideChevronDown
                class="size-3.5 shrink-0 text-ink-gray-5"
                aria-hidden="true"
              />
            </button>
          </template>
        </Link>
        <Select
          v-if="branchOptions.length"
          v-model="filters.branch"
          :class="[CONTROL_SELECT, 'flex-1 sm:flex-none']"
          :options="[
            { label: __('All branches'), value: '' },
            ...branchOptions,
          ]"
          :aria-label="__('Branch')"
        >
          <template #trigger="{ displayValue }">
            <span :class="CONTROL_TILE" aria-hidden="true">
              <LucideStore class="size-3.5" />
            </span>
            <span
              class="min-w-0 flex-1 truncate text-left"
              :class="filters.branch ? 'text-ink-gray-9' : 'text-ink-gray-6'"
              >{{ displayValue || __("All branches") }}</span
            >
            <LucideChevronDown
              class="size-3.5 shrink-0 text-ink-gray-5"
              aria-hidden="true"
            />
          </template>
        </Select>
        <Select
          v-model="filters.channel"
          :class="[CONTROL_SELECT, 'flex-1 sm:flex-none']"
          :options="[{ label: __('All channels'), value: '' }, ...platforms]"
          :aria-label="__('Channel')"
        >
          <template #trigger="{ displayValue }">
            <span :class="CONTROL_TILE" aria-hidden="true">
              <LucideShare2 class="size-3.5" />
            </span>
            <span
              class="min-w-0 flex-1 truncate text-left"
              :class="filters.channel ? 'text-ink-gray-9' : 'text-ink-gray-6'"
              >{{ displayValue || __("All channels") }}</span
            >
            <LucideChevronDown
              class="size-3.5 shrink-0 text-ink-gray-5"
              aria-hidden="true"
            />
          </template>
        </Select>
        <Select
          v-model="filters.status"
          :class="[CONTROL_SELECT, 'flex-1 sm:flex-none']"
          :options="[{ label: __('All statuses'), value: '' }, ...STATUSES]"
          :aria-label="__('Status')"
        >
          <template #trigger="{ displayValue }">
            <span :class="CONTROL_TILE" aria-hidden="true">
              <LucideCircleDot class="size-3.5" />
            </span>
            <span
              class="min-w-0 flex-1 truncate text-left"
              :class="filters.status ? 'text-ink-gray-9' : 'text-ink-gray-6'"
              >{{ displayValue || __("All statuses") }}</span
            >
            <LucideChevronDown
              class="size-3.5 shrink-0 text-ink-gray-5"
              aria-hidden="true"
            />
          </template>
        </Select>
        <Link
          v-model="filters.person"
          doctype="User"
          class="w-full sm:w-auto"
          :filters="{ enabled: 1, user_type: 'System User' }"
          :placeholder="__('Everyone')"
        >
          <template #target="{ togglePopover }">
            <button
              type="button"
              :class="[CONTROL, 'w-full sm:w-auto']"
              aria-haspopup="listbox"
              :aria-label="__('Person: {0}', personLabel || __('Everyone'))"
              @click="togglePopover()"
            >
              <span :class="CONTROL_TILE" aria-hidden="true">
                <LucideUsers class="size-3.5" />
              </span>
              <span
                class="min-w-0 flex-1 truncate text-left"
                :class="filters.person ? 'text-ink-gray-9' : 'text-ink-gray-6'"
                >{{ personLabel || __("Everyone") }}</span
              >
              <LucideChevronDown
                class="size-3.5 shrink-0 text-ink-gray-5"
                aria-hidden="true"
              />
            </button>
          </template>
        </Link>
        <button
          v-if="hasFilters"
          type="button"
          class="inline-flex h-10 items-center rounded-[10px] px-3 text-[13px] font-medium text-ink-gray-6 hover:bg-surface-gray-2 hover:text-ink-gray-8 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3"
          @click="clearFilters"
        >
          {{ __("Clear") }}
        </button>
        <div class="hidden flex-1 sm:block" />
        <div
          v-if="view === 'calendar'"
          class="hidden items-center gap-3 text-xs text-ink-gray-6 lg:flex"
          aria-hidden="true"
        >
          <span
            v-for="s in legend"
            :key="s.label"
            class="flex items-center gap-1.5"
          >
            <span class="size-2 rounded-sm" :class="s.swatch" />{{ s.label }}
          </span>
        </div>
        <button
          type="button"
          class="inline-flex h-10 items-center gap-2 rounded-[10px] border pl-2 pr-3 text-[13px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3"
          :class="
            myPostsOn
              ? 'border-brand bg-brand-soft text-brand-ink'
              : 'border-dashed border-outline-gray-3 bg-surface-base text-ink-gray-8 hover:bg-surface-gray-1'
          "
          :aria-pressed="myPostsOn"
          :title="
            view === 'tasks'
              ? __('Tasks assigned to me')
              : __('Posts I am on, in any role')
          "
          @click="filters.person = myPostsOn ? '' : auth.userId"
        >
          <span
            class="grid size-[22px] place-items-center rounded-[6px]"
            :class="
              myPostsOn ? 'bg-brand text-brand-on' : 'bg-brand-soft text-brand'
            "
            aria-hidden="true"
          >
            <LucideUser class="size-3.5" />
          </span>
          {{ view === "tasks" ? __("My tasks") : __("My posts") }}
        </button>
      </div>
    </div>

    <div class="flex min-h-0 flex-1">
      <div
        class="relative flex min-w-0 flex-1 flex-col gap-4 px-4 pb-10 pt-5 md:px-8"
      >
        <div class="flex flex-wrap items-center gap-2.5">
          <div class="max-w-full overflow-x-auto">
            <ViewTabs
              v-model="view"
              :options="
                VIEWS.map((v) => ({
                  value: v.key,
                  label: v.label,
                  icon: v.icon,
                }))
              "
              :aria-label="__('View')"
            />
          </div>
          <template v-if="view !== 'calendar'">
            <div class="flex items-center gap-2">
              <button
                type="button"
                class="inline-flex h-10 items-center rounded-[10px] border px-3.5 text-[13px] font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight focus-visible:ring-offset-1"
                :class="
                  showingToday
                    ? 'border-brand bg-brand text-brand-on shadow-sm hover:bg-brand-hover'
                    : 'border-outline-gray-3 bg-surface-base text-ink-gray-8 hover:bg-surface-gray-1'
                "
                :aria-pressed="showingToday"
                :title="__('Go to today (T)')"
                @click="goToday"
              >
                {{ __("Today") }}
              </button>
              <div
                class="inline-flex h-10 items-center divide-x divide-outline-gray-3 overflow-hidden rounded-[10px] border border-outline-gray-3 bg-surface-base"
              >
                <button
                  type="button"
                  :class="STEP_BTN"
                  :aria-label="__('Previous {0}', periodNoun)"
                  :title="__('Previous {0} (←)', periodNoun)"
                  @click="shiftPeriod(-1)"
                >
                  <LucideChevronLeft class="size-4" aria-hidden="true" />
                </button>
                <button
                  type="button"
                  :class="STEP_BTN"
                  :aria-label="__('Next {0}', periodNoun)"
                  :title="__('Next {0} (→)', periodNoun)"
                  @click="shiftPeriod(1)"
                >
                  <LucideChevronRight class="size-4" aria-hidden="true" />
                </button>
              </div>
              <!-- the button opens the browser's date picker, anchored to the hidden input -->
              <span class="relative inline-flex">
                <button
                  type="button"
                  class="inline-flex h-10 items-center gap-1 rounded-[10px] px-2 text-lg font-semibold text-ink-gray-9 hover:bg-surface-gray-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3"
                  :title="__('Pick a date')"
                  :aria-label="__('Pick a date, showing {0}', periodLabel)"
                  @click="openDatePicker"
                >
                  {{ periodLabel }}
                  <LucideChevronDown
                    class="size-4 text-ink-gray-5"
                    aria-hidden="true"
                  />
                </button>
                <input
                  ref="dateInput"
                  v-model="anchor"
                  type="date"
                  class="pointer-events-none absolute inset-0 opacity-0"
                  aria-hidden="true"
                  tabindex="-1"
                />
              </span>
            </div>
            <div class="flex-1" />
            <!-- the rows on screen, under the same filters, as a PDF -->
            <Button
              v-if="view === 'sheet'"
              size="md"
              :title="__('Download this {0} as a PDF', periodNoun)"
              @click="downloadSheetPdf"
            >
              <template #prefix>
                <LucideFileDown class="size-4" aria-hidden="true" />
              </template>
              <span class="sr-only sm:not-sr-only">{{
                __("Download PDF")
              }}</span>
            </Button>
            <div
              class="inline-flex h-10 items-center rounded-[10px] bg-surface-gray-2 p-1"
              role="group"
              :aria-label="__('Period')"
            >
              <button
                v-for="p in PERIODS"
                :key="p.key"
                type="button"
                :aria-pressed="period === p.key"
                :class="[SEGMENT, period === p.key ? SEGMENT_ON : SEGMENT_OFF]"
                @click="period = p.key"
              >
                {{ p.label }}
              </button>
            </div>
          </template>
        </div>
        <YourTasksStrip
          v-if="view !== 'tasks'"
          :data="contentTasks.data"
          @open="openMyTasks"
        />
        <div
          v-if="
            (view === 'board' || view === 'sheet') && occasionsInRange.length
          "
          class="flex flex-wrap items-center gap-2"
          role="group"
          :aria-label="__('Occasions')"
        >
          <span class="mr-0.5 text-sm font-medium text-ink-gray-6">{{
            __("Occasions")
          }}</span>
          <button
            v-for="o in occasionsInRange"
            :key="`${o.date}-${o.occasion}`"
            type="button"
            class="inline-flex h-9 items-center gap-2 rounded-full border border-outline-gray-2 bg-surface-base pl-1.5 pr-3 text-[13px] text-ink-gray-8 hover:bg-surface-gray-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3 disabled:cursor-default disabled:hover:bg-surface-base"
            :title="o.idea || ''"
            :aria-label="
              __(
                'Add an entry for {0} on {1}',
                o.occasion,
                dayjs(o.date).format('D MMMM')
              )
            "
            :disabled="!auth.canEditContent"
            @click="openAdd(o.date, o.occasion)"
          >
            <span
              class="grid size-6 place-items-center rounded-full bg-warning-soft text-warning"
              aria-hidden="true"
            >
              <LucideSparkles class="size-3" />
            </span>
            <span class="font-mono tabular-nums text-ink-gray-6">{{
              dayjs(o.date).format("D MMM")
            }}</span>
            {{ o.occasion }}
          </button>
        </div>
        <div
          v-if="view !== 'calendar' && period !== 'month'"
          class="grid grid-cols-7 gap-1 sm:gap-2"
          role="group"
          :aria-label="__('Days of the week')"
        >
          <button
            v-for="d in weekDays"
            :key="d.date"
            type="button"
            class="flex min-h-[54px] min-w-0 flex-col items-center justify-center gap-0.5 rounded-xl px-0.5 py-1 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight focus-visible:ring-offset-1 sm:h-[54px]"
            :class="
              d.selected
                ? 'border-2 border-brand bg-brand-soft'
                : 'border border-outline-gray-2 bg-surface-base hover:bg-surface-gray-1'
            "
            :aria-pressed="d.selected"
            :aria-label="d.ariaLabel"
            :title="d.special ? __('Special day: {0}', d.special) : undefined"
            @click="openDay(d.date)"
          >
            <span
              class="text-2xs font-semibold uppercase leading-none tracking-[0.08em]"
              :class="d.selected ? 'text-brand-ink' : 'text-ink-gray-6'"
              >{{ d.weekday }}</span
            >
            <span
              class="grid h-5 min-w-[1.5rem] place-items-center rounded-[6px] px-1 font-mono text-base font-medium leading-none tabular-nums"
              :class="[
                d.selected ? 'bg-brand text-brand-on' : 'text-ink-gray-9',
                // today keeps its ring when it is also the selected day,
                // offset so the orange never sits directly on the teal fill
                d.isToday &&
                  (d.selected
                    ? 'font-semibold ring-2 ring-highlight ring-offset-1 ring-offset-brand-soft'
                    : 'font-semibold ring-2 ring-inset ring-highlight'),
              ]"
              >{{ d.day }}</span
            >
            <span
              class="flex min-h-4 flex-wrap items-center justify-center gap-1 text-2xs tabular-nums"
            >
              <span
                v-if="d.count && d.missed"
                class="inline-flex h-4 items-center gap-1 rounded-full bg-danger-soft px-1.5 font-mono font-medium text-danger"
              >
                <span
                  class="size-[5px] rounded-full bg-danger"
                  aria-hidden="true"
                />{{ d.count }}
              </span>
              <span
                v-else-if="d.count"
                class="inline-flex h-4 items-center rounded-full bg-surface-gray-2 px-1.5 font-mono font-medium text-ink-gray-7"
                >{{ d.count }}</span
              >
              <span v-else class="text-ink-gray-4">–</span>
              <span
                v-if="d.special"
                class="grid size-4 place-items-center rounded-full bg-warning-soft text-warning"
              >
                <LucideStar class="size-2 fill-current" aria-hidden="true" />
              </span>
            </span>
          </button>
        </div>
        <!-- posts saved before a date was required have no slot, so list them here -->
        <div
          v-if="undated.data?.length"
          class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-3"
          role="status"
        >
          <div class="flex flex-wrap items-center gap-3">
            <span
              class="grid size-9 shrink-0 place-items-center rounded-[10px] bg-surface-gray-2 text-ink-gray-6"
              aria-hidden="true"
            >
              <LucideCalendarX class="size-[18px]" />
            </span>
            <p class="min-w-0 flex-1 text-[13px] text-ink-gray-8">
              {{ undatedText[0]
              }}<strong class="font-semibold text-ink-gray-9">{{
                undatedCount
              }}</strong
              >{{ undatedText[1] }}
            </p>
            <button
              type="button"
              class="inline-flex h-9 items-center rounded-[10px] border border-outline-gray-3 bg-surface-base px-3 text-sm font-medium text-ink-gray-8 hover:bg-surface-gray-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3"
              :aria-expanded="showUndated"
              @click="showUndated = !showUndated"
            >
              {{
                showUndated
                  ? __("Hide")
                  : undated.data.length === 1
                  ? __("Show it")
                  : __("Show them")
              }}
            </button>
          </div>
          <ul v-if="showUndated" class="flex flex-wrap gap-1.5">
            <li v-for="p in undated.data" :key="p.name">
              <button
                type="button"
                class="rounded-[10px] border border-outline-gray-2 bg-surface-base px-2.5 py-1.5 text-left text-sm text-ink-gray-8 hover:bg-surface-gray-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3"
                :title="__('Open it and set a posting date')"
                @click="openPost(p.name)"
              >
                {{ copyOf(p) }}
                <span class="text-xs text-ink-gray-6">· {{ clientOf(p) }}</span>
              </button>
            </li>
          </ul>
        </div>
        <div
          v-if="(view === 'calendar' ? posts : monthPosts).error"
          class="absolute inset-x-4 top-5 z-10 flex items-center justify-between gap-3 rounded-xl bg-danger-soft px-4 py-2.5 text-base text-danger md:inset-x-8"
          role="alert"
        >
          {{ __("Couldn't load posts.") }}
          <Button size="sm" :label="__('Retry')" @click="refresh()" />
        </div>
        <!-- relative, so absolutely placed bits inside (screen-reader-only labels) are clipped
             by this list's scroll instead of stretching the whole page -->
        <div
          v-if="view !== 'calendar'"
          class="relative min-h-0 flex-1 overflow-y-auto"
        >
          <ContentBoard
            v-if="view === 'board'"
            :posts="visiblePosts"
            :month="rangeKey"
            :period="period"
            :day="period === 'day' ? anchor : ''"
            :loading="monthPosts.loading"
            :filters-customer="filters.customer"
            :task-data="contentTasks.data"
            v-model:selected="selectedPosts"
            @open="openPost"
            @add="openAdd"
            @action="openAction"
            @changed="refresh"
            @send-to-manager="managerOpen = true"
          />
          <ContentTasks
            v-else-if="view === 'tasks'"
            :data="contentTasks.data"
            :loading="contentTasks.loading"
            :error="contentTasks.error"
            :person="filters.person"
            :period-text="periodText"
            :period-key="rangeKey"
            @open-post="openPost"
            @reassign="(post, role) => openAction(post, 'assign', role)"
            @changed="refresh"
            @retry="contentTasks.reload()"
            @clear-filters="clearFilters"
            @show-everyone="filters.person = ''"
          />
          <ContentSheet
            v-else
            :month="rangeKey"
            :period="period"
            :posts="visiblePosts"
            :loading="monthPosts.loading"
            :filters-customer="filters.customer"
            @open="openPost"
          />
        </div>
        <div
          v-else
          class="flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-outline-gray-2 bg-surface-base p-4 md:p-5"
        >
          <Calendar
            :events="events"
            :config="calendarConfig"
            :on-click="
              ({ calendarEvent }) => openPost(String(calendarEvent.id))
            "
            :on-cell-click="onCellClick"
            @update="onReschedule"
            @range-change="onRangeChange"
          />
        </div>
      </div>
    </div>

    <PostDialog
      v-model:open="dialogOpen"
      :post="selectedPost"
      @saved="refresh"
    />
    <AddEntryDialog
      v-model:open="addOpen"
      :customer="filters.customer"
      :branch="filters.branch"
      :date="addDate"
      :special-day="addSpecialDay"
      @saved="refresh"
    />
    <EntryActionDialog
      v-model:open="actionOpen"
      :post="actionPost"
      :action="actionKind"
      :role="actionRole"
      :publish-on="actionPublishOn"
      @done="refresh"
    />
    <SharePortalDialog
      v-model:open="shareOpen"
      :customer="filters.customer"
      :branch="filters.branch"
      :start="rangeStart.format('YYYY-MM-DD')"
      :end="rangeEnd.format('YYYY-MM-DD')"
      :period-label="periodLabel"
      @sent="refresh"
    />
    <ManagerApprovalDialog
      v-model:open="managerOpen"
      :posts="managerPosts"
      @sent="onSentToManager"
    />
  </div>
</template>

<script setup lang="ts">
import { Link } from "@/components";
import LayoutHeader from "@/components/LayoutHeader.vue";
import ViewTabs from "@/components/ViewTabs.vue";
import { __ } from "@/translation";
import {
  Button,
  Calendar,
  call,
  createResource,
  dayjs,
  Select,
  toast,
} from "frappe-ui";
import { useListUpdate } from "@/composables/realtime";
import { useEventListener, useStorage } from "@vueuse/core";
import { computed, markRaw, nextTick, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import LucideBuilding2 from "~icons/lucide/building-2";
import LucideCalendarDays from "~icons/lucide/calendar-days";
import LucideChartColumn from "~icons/lucide/chart-column";
import LucideChevronDown from "~icons/lucide/chevron-down";
import LucideChevronLeft from "~icons/lucide/chevron-left";
import LucideChevronRight from "~icons/lucide/chevron-right";
import LucideCircleDot from "~icons/lucide/circle-dot";
import LucideLayoutList from "~icons/lucide/layout-list";
import LucideListChecks from "~icons/lucide/list-checks";
import LucidePlus from "~icons/lucide/plus";
import LucideRadio from "~icons/lucide/radio";
import LucideMail from "~icons/lucide/mail";
import LucideShare2 from "~icons/lucide/share-2";
import LucideFileDown from "~icons/lucide/file-down";
import LucideSheet from "~icons/lucide/sheet";
import LucideCalendarSync from "~icons/lucide/calendar-sync";
import LucideSparkles from "~icons/lucide/sparkles";
import LucideStar from "~icons/lucide/star";
import LucideStore from "~icons/lucide/store";
import LucideCalendarX from "~icons/lucide/calendar-x";
import LucideUser from "~icons/lucide/user";
import LucideUsers from "~icons/lucide/users";
import { useAuthStore } from "@/stores/auth";
import { useUserStore } from "@/stores/user";
import {
  type ContentOccasion,
  type ContentPost,
  type EntryAction,
  CLOSED_STATUSES,
  isMissed,
  platformsOf,
  clientApproval,
  stageColor,
  STATUSES,
  TEAM_ROLES,
  type TeamRole,
  clientOf,
  copyOf,
} from "./constants";
import { useContentOptions } from "./contentOptions";
import { useCustomerBranches } from "./branches";
import { useToday } from "@/composables/today";
import AddEntryDialog from "./components/AddEntryDialog.vue";
import ContentBoard from "./components/ContentBoard.vue";
import ContentSheet from "./components/ContentSheet.vue";
import ContentTasks from "./components/ContentTasks.vue";
import EntryActionDialog from "./components/EntryActionDialog.vue";
import PostDialog from "./components/PostDialog.vue";
import ManagerApprovalDialog from "./components/ManagerApprovalDialog.vue";
import SharePortalDialog from "./components/SharePortalDialog.vue";
import YourTasksStrip from "./components/YourTasksStrip.vue";

// dragging a post reschedules it, which only editors may do
const calendarConfig = computed(() => ({
  defaultMode: "Month",
  disableModes: ["Day"],
  isEditMode: useAuthStore().canEditContent,
  enableShortcuts: false,
  timeFormat: "12h",
  eventIcons: {},
}));

// shared looks for the header, filter bar and toolbar controls
const CONTROL =
  "inline-flex h-10 min-w-[150px] items-center gap-2 rounded-[10px] border border-outline-gray-3 bg-surface-base pl-2 pr-2.5 text-[13px] transition-colors hover:border-outline-gray-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3";
// the Select trigger brings its own size and padding, so these win over it
const CONTROL_SELECT =
  "!h-10 !min-h-10 min-w-[150px] !gap-2 !rounded-[10px] !border-outline-gray-3 !bg-surface-base !pl-2 !pr-2.5 !text-[13px] hover:!border-outline-gray-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3";
const CONTROL_TILE =
  "grid size-6 shrink-0 place-items-center rounded-[6px] bg-surface-gray-2 text-ink-gray-6";
const SEGMENT =
  "inline-flex h-8 items-center gap-1.5 rounded-[8px] px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3";
// the same white pill on a light track as frappe-ui's TabButtons (theme.css)
const SEGMENT_ON =
  "bg-surface-base font-semibold text-ink-gray-9 shadow-[0_1px_2px_rgb(15_23_42/0.08)]";
const SEGMENT_OFF = "font-medium text-ink-gray-6 hover:text-ink-gray-8";
const STEP_BTN =
  "grid h-full w-10 place-items-center text-ink-gray-7 hover:bg-surface-gray-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-outline-gray-3";

const legend = [
  { label: __("Planning"), swatch: "bg-info" },
  { label: __("Internal review"), swatch: "bg-warning" },
  { label: __("Awaiting client"), swatch: "bg-danger" },
  { label: __("Client approved"), swatch: "bg-success" },
];

const CLIENT_COLOR: Record<string, string> = {
  awaiting: "red",
  approved: "green",
};

// the status text says it too, so the colour is never the only cue
function clientLabel(status: string) {
  const state = clientApproval(status);
  return state
    ? ` (${
        state === "awaiting" ? __("Awaiting client") : __("Client approved")
      })`
    : "";
}

type View = "board" | "calendar" | "sheet" | "tasks";
const VIEWS: { key: View; label: string; icon: unknown }[] = [
  { key: "board", label: __("Board"), icon: markRaw(LucideLayoutList) },
  { key: "calendar", label: __("Calendar"), icon: markRaw(LucideCalendarDays) },
  { key: "sheet", label: __("Sheet"), icon: markRaw(LucideSheet) },
  { key: "tasks", label: __("Tasks"), icon: markRaw(LucideListChecks) },
];
const view = useStorage<View>("helpdesk-content-view", "board");

type Period = "day" | "week" | "month";
const PERIODS: { key: Period; label: string }[] = [
  { key: "day", label: __("Day") },
  { key: "week", label: __("Week") },
  { key: "month", label: __("Month") },
];
const period = useStorage<Period>("helpdesk-content-period", "month");
const today = useToday();
// any date inside the period on screen; the period is worked out from it
const anchor = ref(today.value);

const rangeStart = computed(() =>
  dayjs(anchor.value || today.value).startOf(period.value)
);
const rangeEnd = computed(() =>
  dayjs(anchor.value || today.value).endOf(period.value)
);
// Day view loads its whole week so the day strip can show counts
const fetchStart = computed(() =>
  period.value === "day" ? rangeStart.value.startOf("week") : rangeStart.value
);
const fetchEnd = computed(() =>
  period.value === "day" ? rangeEnd.value.endOf("week") : rangeEnd.value
);
const rangeKey = computed(
  () => `${period.value}:${rangeStart.value.format("YYYY-MM-DD")}`
);
const fetchKey = computed(
  () =>
    `${fetchStart.value.format("YYYY-MM-DD")}:${fetchEnd.value.format(
      "YYYY-MM-DD"
    )}`
);

// the Sheet's day, week or month under the same filters (helpdesk.content_sheet_report)
function downloadSheetPdf() {
  const params = new URLSearchParams({
    start: rangeStart.value.format("YYYY-MM-DD"),
    end: rangeEnd.value.format("YYYY-MM-DD"),
  });
  for (const key of [
    "customer",
    "branch",
    "channel",
    "status",
    "person",
  ] as const)
    if (filters[key]) params.set(key, filters[key]);
  window.open(
    `/api/method/helpdesk.api.content_board.export_sheet_pdf?${params}`,
    "_blank"
  );
}

const visiblePosts = computed(() =>
  (monthPosts.data ?? []).filter((p: ContentPost) => {
    const d = dayjs(p.publish_on);
    return !d.isBefore(rangeStart.value) && !d.isAfter(rangeEnd.value);
  })
);

const weekDays = computed(() => {
  const start = dayjs(anchor.value || today.value).startOf("week");
  const posts: ContentPost[] = monthPosts.data ?? [];
  return Array.from({ length: 7 }, (_, i) => {
    const day = start.add(i, "day");
    const date = day.format("YYYY-MM-DD");
    const onDay = posts.filter(
      (p) => dayjs(p.publish_on).format("YYYY-MM-DD") === date
    );
    const missed = onDay.some((p) => isMissed(p));
    const special = onDay.find((p) => p.special_day)?.special_day;
    const isToday = date === today.value;
    return {
      date,
      weekday: day.format("ddd"),
      day: day.format("D"),
      count: onDay.length,
      missed,
      special,
      isToday,
      selected: period.value === "day" && date === anchor.value,
      ariaLabel: `${day.format("dddd D MMMM")}${
        isToday ? `, ${__("today")}` : ""
      }: ${onDay.length} ${onDay.length === 1 ? __("post") : __("posts")}${
        missed ? `, ${__("some missed")}` : ""
      }${special ? `, ${__("special day: {0}", special)}` : ""}`,
    };
  });
});

function openDay(date: string) {
  anchor.value = date;
  period.value = "day";
}

const dateInput = ref<HTMLInputElement | null>(null);
function openDatePicker() {
  const input = dateInput.value;
  if (!input) return;
  try {
    input.showPicker();
  } catch {
    input.focus();
  }
}

// ← / → move by a period, T jumps to today (not while typing)
useEventListener(window, "keydown", (e: KeyboardEvent) => {
  if (view.value === "calendar" || e.metaKey || e.ctrlKey || e.altKey) return;
  const target = e.target as HTMLElement | null;
  if (
    target?.closest(
      "input, textarea, select, [contenteditable], [role=dialog], [role=combobox], [role=listbox]"
    )
  )
    return;
  if (e.key === "ArrowLeft") shiftPeriod(-1);
  else if (e.key === "ArrowRight") shiftPeriod(1);
  else if (e.key === "t" || e.key === "T") goToday();
  else return;
  e.preventDefault();
});
const periodNoun = computed(
  () => ({ day: __("day"), week: __("week"), month: __("month") }[period.value])
);
const periodLabel = computed(() => {
  const start = rangeStart.value;
  if (period.value === "day") return start.format("ddd, D MMM YYYY");
  if (period.value === "month") return start.format("MMMM YYYY");
  const end = rangeEnd.value;
  return start.month() === end.month()
    ? `${start.format("D")} – ${end.format("D MMM YYYY")}`
    : `${start.format("D MMM")} – ${end.format("D MMM YYYY")}`;
});

// the Tasks view's empty states and Done heading name the period on screen
const periodText = computed(() =>
  period.value === "day"
    ? __("on {0}", periodLabel.value)
    : __("in {0}", periodLabel.value)
);

// teal while the day, week or month on screen holds today; the button still works then
const showingToday = computed(
  () =>
    !dayjs(today.value).isBefore(rangeStart.value, "day") &&
    !dayjs(today.value).isAfter(rangeEnd.value, "day")
);

// Today always works: it moves to today's period and, when that period is already on
// screen (a week or month), brings today's posts (or the "today" marker) into view
async function goToday() {
  anchor.value = today.value;
  await nextTick();
  (
    document.getElementById(`day-${today.value}`) ??
    document.getElementById("day-today")
  )?.scrollIntoView({
    block: "start",
    behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
      ? "auto"
      : "smooth",
  });
}

function shiftPeriod(by: number) {
  anchor.value = dayjs(anchor.value || today.value)
    .add(by, period.value)
    .format("YYYY-MM-DD");
}

const filters = reactive({
  customer: "",
  branch: "",
  channel: "",
  status: "",
  person: "",
});
const { branchesOf } = useCustomerBranches();
const branchOptions = computed(() =>
  branchesOf(filters.customer, filters.branch).map((b) => ({
    label: b.branch_name,
    value: b.name,
  }))
);
// a branch belongs to one customer, so picking another customer drops it
watch(
  () => filters.customer,
  () => (filters.branch = "")
);
const range = ref<{ start: string; end: string } | null>(null);
const myPostsOn = computed(() => filters.person === auth.userId);
const userStore = useUserStore();
const personLabel = computed(() => {
  if (!filters.person) return "";
  const users: { name: string; full_name?: string }[] =
    userStore.users.data ?? [];
  return (
    users.find((u) => u.name === filters.person)?.full_name || filters.person
  );
});
const hasFilters = computed(
  () =>
    !!(
      filters.customer ||
      filters.branch ||
      filters.channel ||
      filters.status ||
      filters.person
    )
);

/** Posts the chosen person is on, in any role, each listed once. */
function personQuery() {
  const u = filters.person;
  if (!u) return {};
  return {
    or_filters: [
      ...TEAM_ROLES.map((r) => [r.field, "=", u]),
      // or one of several people on a role
      ["HD Content Post Member", "user", "=", u],
    ],
    // filtering on the member table joins it, which repeats a post once per member
    group_by: "`tabHD Content Post`.`name`",
  };
}

function baseFilters() {
  const f: Record<string, unknown> = {};
  if (filters.customer) f.customer = filters.customer;
  if (filters.branch) f.branch = filters.branch;
  // a post can go out on several platforms; channel is only the first
  if (filters.channel) f.platforms = ["like", `%${filters.channel}%`];
  // cancelled posts stay off the calendar unless asked for
  f.status = filters.status || ["!=", "Cancelled"];
  return f;
}

const FIELDS = [
  "name",
  "title",
  "format",
  "status",
  "channel",
  "platforms",
  "customer",
  "branch",
  "special_day",
  "publish_on",
  "meta_publish_on",
  "meta_boosted",
  "manager_decision",
  "manager_feedback",
  "manager_requested_by",
];

const posts = createResource({
  url: "frappe.client.get_list",
  makeParams: () => ({
    doctype: "HD Content Post",
    fields: FIELDS,
    filters: {
      ...baseFilters(),
      publish_on: ["between", [range.value!.start, range.value!.end]],
    },
    ...personQuery(),
    order_by: "`tabHD Content Post`.`publish_on` asc",
    limit_page_length: 1000,
  }),
});

// Board and Sheet show cancelled posts too, behind their own filter
const BOARD_FIELDS = [
  ...FIELDS,
  "caption",
  "brief",
  "concept",
  "writer",
  "designer",
  "marketer",
  "video_editor",
  "writer_hours",
  "designer_hours",
  "video_editor_hours",
  "marketer_hours",
  "published_on",
  "published_url",
  "times_postponed",
];
const monthPosts = createResource({
  url: "frappe.client.get_list",
  makeParams: () => {
    const f = baseFilters();
    if (!filters.status) delete f.status;
    return {
      doctype: "HD Content Post",
      fields: BOARD_FIELDS,
      filters: {
        ...f,
        publish_on: [
          "between",
          [
            fetchStart.value.format("YYYY-MM-DD 00:00:00"),
            fetchEnd.value.format("YYYY-MM-DD 23:59:59"),
          ],
        ],
      },
      ...personQuery(),
      order_by: "`tabHD Content Post`.`publish_on` asc",
      limit_page_length: 1000,
    };
  },
});

const auth = useAuthStore();
const { platforms } = useContentOptions();

// festivals and national days in the period; a customer's (or branch's) package picks its regions
const occasions = createResource({
  url: "helpdesk.api.content_board.get_occasions",
  makeParams: () => ({
    start: fetchStart.value.format("YYYY-MM-DD"),
    end: fetchEnd.value.format("YYYY-MM-DD"),
    customer: filters.customer || undefined,
    branch: filters.branch || undefined,
  }),
});
const occasionsInRange = computed<ContentOccasion[]>(() =>
  (occasions.data ?? []).filter(
    (o: ContentOccasion) =>
      !dayjs(o.date).isBefore(rangeStart.value, "day") &&
      !dayjs(o.date).isAfter(rangeEnd.value, "day")
  )
);

const events = computed(() =>
  (posts.data ?? []).map((p: ContentPost) => {
    const start = dayjs(p.publish_on);
    return {
      id: p.name,
      // ★ marks a special-day post on the month and week grid
      title: `${p.special_day ? `★ ${p.special_day} · ` : ""}${platformsOf(
        p
      ).join(", ")} · ${copyOf(p)}${
        p.meta_publish_on
          ? ` · ${__(
              "Auto-publish {0}",
              dayjs(p.meta_publish_on).format("h:mm A")
            )}`
          : ""
      }${p.meta_boosted ? ` · ${__("Boosted")}` : ""}`,
      participant: `${p.status}${clientLabel(p.status)} · ${clientOf(p)}`,
      fromDate: start.format("YYYY-MM-DD"),
      toDate: start.format("YYYY-MM-DD"),
      fromTime: start.format("HH:mm"),
      toTime: start.add(30, "minute").format("HH:mm"),
      // the client's decision is what the calendar is for: red until they approve
      color:
        CLIENT_COLOR[clientApproval(p.status) ?? ""] ?? stageColor(p.status),
    };
  })
);

function onRangeChange({
  startDate,
  endDate,
}: {
  startDate: string;
  endDate: string;
}) {
  range.value = {
    start: dayjs(startDate).startOf("day").format("YYYY-MM-DD HH:mm:ss"),
    end: dayjs(endDate).endOf("day").format("YYYY-MM-DD HH:mm:ss"),
  };
  posts.reload();
  contentTasks.reload();
}

// posts saved before a posting date was required; opening one asks for a date
const showUndated = ref(false);
const undated = createResource({
  url: "frappe.client.get_list",
  makeParams: () => ({
    doctype: "HD Content Post",
    fields: ["name", "title", "format", "customer", "branch"],
    filters: {
      ...baseFilters(),
      // a cancelled post needs no date, so it never needs fixing
      status:
        filters.status && filters.status !== "Cancelled"
          ? filters.status
          : ["!=", "Cancelled"],
      publish_on: ["is", "not set"],
    },
    ...personQuery(),
    // named in full: My posts joins the member table, which has its own creation column
    order_by: "`tabHD Content Post`.`creation` desc",
    limit_page_length: 100,
  }),
});

// the count and its noun are set in bold, so split the translated sentence around them
const COUNT_MARK = "\u0000";
const undatedCount = computed(() => {
  const n = undated.data?.length ?? 0;
  return n === 1 ? __("1 post") : __("{0} posts", n);
});
const undatedText = computed(() => {
  const n = undated.data?.length ?? 0;
  const sentence =
    n === 1
      ? __("{0} has no posting date, so it isn't on the calendar.", COUNT_MARK)
      : __(
          "{0} have no posting date, so they aren't on the calendar.",
          COUNT_MARK
        );
  // a translation may drop or repeat the placeholder: show the count once, keep all its text
  const parts = sentence.split(COUNT_MARK);
  if (parts.length === 1) return ["", ` ${sentence}`];
  return [parts[0], parts.slice(1).join("")];
});

// the role tasks of the posts on screen: the Tasks view, the "Your tasks" strip,
// the role boxes' steps and the board cards' parts line (docs/content-calendar.md)
const contentTasks = createResource({
  url: "helpdesk.api.content_tasks.get_content_tasks",
  makeParams: () => {
    const calendar = view.value === "calendar" && range.value;
    return {
      start: calendar
        ? range.value!.start.slice(0, 10)
        : rangeStart.value.format("YYYY-MM-DD"),
      end: calendar
        ? range.value!.end.slice(0, 10)
        : rangeEnd.value.format("YYYY-MM-DD"),
      customer: filters.customer || undefined,
      branch: filters.branch || undefined,
      channel: filters.channel || undefined,
      status: filters.status || undefined,
    };
  },
});
// someone starting, pausing or finishing a task shows here without a reload
useListUpdate("Task", contentTasks);

function refresh() {
  undated.reload();
  if (view.value === "calendar") {
    if (range.value) {
      posts.reload();
      contentTasks.reload();
    }
  } else {
    monthPosts.reload();
    occasions.reload();
    contentTasks.reload();
  }
}

// The Tasks view opens on the viewer's own tasks, unless they lead the content team
// (heads, coordinators, admins), who start on everyone's. The person filter switches
// between them; leaving the view drops the filter it set by itself. Watched before
// the filters, so opening the page on the Tasks view loads once.
let autoPerson = false;
const seesAllTasks = computed(() => auth.canEditContent || auth.isDmHead);
watch(
  view,
  (current) => {
    if (current === "tasks") {
      if (!filters.person && !seesAllTasks.value) {
        filters.person = auth.userId;
        autoPerson = true;
      }
    } else if (autoPerson) {
      autoPerson = false;
      if (filters.person === auth.userId) filters.person = "";
    }
  },
  { immediate: true }
);

watch(filters, refresh);
watch([view, fetchKey], refresh, { immediate: true });
// Day view loads its whole week of posts but the tasks of only the day, so moving
// to another day of the same week reloads just the tasks
watch([rangeKey, fetchKey], ([, fetch], [, before]) => {
  if (fetch === before && view.value !== "calendar") contentTasks.reload();
});

function openMyTasks() {
  filters.person = auth.userId;
  autoPerson = false;
  view.value = "tasks";
}

function clearFilters() {
  Object.assign(filters, {
    customer: "",
    branch: "",
    channel: "",
    status: "",
    person: "",
  });
}

// Dragging a post to another day or time is a postpone: the calendar snaps back and the
// Postpone dialog opens on the new time, so it asks for a reason and is counted like any other
function onReschedule(event: {
  id?: string | number;
  fromDate?: string;
  fromTime?: string;
}) {
  posts.reload();
  const post = (posts.data ?? []).find(
    (p: ContentPost) => p.name === String(event.id)
  );
  if (!post || !event.fromDate) return;
  if (CLOSED_STATUSES.includes(post.status)) {
    toast.error(__("A {0} post can't be postponed", __(post.status)));
    return;
  }
  openAction(post, "postpone");
  actionPublishOn.value = `${event.fromDate} ${event.fromTime || "10:00"}`;
}

// --- dialog ---

const dialogOpen = ref(false);
const shareOpen = ref(false);
// entries picked on the board to send for manager approval
const selectedPosts = ref<string[]>([]);
const managerOpen = ref(false);
const managerPosts = computed(() =>
  visiblePosts.value.filter((p) => selectedPosts.value.includes(p.name))
);
function onSentToManager() {
  selectedPosts.value = [];
  refresh();
}
const selectedPost = ref<{ name?: string; publish_on?: string } | null>(null);

function openPost(name: string) {
  selectedPost.value = { name };
  dialogOpen.value = true;
}

// Missed-post alert emails link to /content?post=<name>; the Client report links to a
// client (?customer=) and its tasks (?view=tasks)
const route = useRoute();
if (typeof route.query.post === "string") openPost(route.query.post);
if (typeof route.query.customer === "string")
  filters.customer = route.query.customer;
if (VIEWS.some((v) => v.key === route.query.view))
  view.value = route.query.view as View;

const addOpen = ref(false);
const addDate = ref("");
const addSpecialDay = ref("");

// an occasion chip fills in its name as the entry's special day
function openAdd(date?: string, specialDay?: string) {
  if (!auth.canEditContent) return;
  addDate.value = date || "";
  addSpecialDay.value = specialDay || "";
  addOpen.value = true;
}

function onCellClick({ date }: { date: Date | string }) {
  openAdd(dayjs(date).format("YYYY-MM-DD"));
}

const actionOpen = ref(false);
const actionPost = ref<ContentPost | null>(null);
const actionKind = ref<EntryAction | null>(null);
const actionRole = ref<TeamRole | undefined>();
// the time a post was dragged to, for the Postpone dialog
const actionPublishOn = ref("");

function openAction(post: ContentPost, action: EntryAction, role?: TeamRole) {
  actionPublishOn.value = "";
  actionPost.value = post;
  actionKind.value = action;
  actionRole.value = role;
  actionOpen.value = true;
}
</script>
