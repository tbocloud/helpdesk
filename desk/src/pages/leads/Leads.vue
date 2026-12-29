<template>
  <div class="flex h-full flex-col">
    <LayoutHeader :title="heading.title" :subtitle="heading.subtitle">
      <template #right-header>
        <Button
          size="md"
          :loading="isList && leads.loading && !!data"
          :aria-label="__('Refresh leads')"
          @click="refresh"
        >
          <template #icon>
            <LucideRefreshCw class="size-[18px]" aria-hidden="true" />
          </template>
        </Button>
        <!-- each day's follow-ups and meetings -->
        <Button
          size="md"
          :label="__('Calendar')"
          :route="{ name: 'LeadsCalendar' }"
        >
          <template #prefix>
            <LucideCalendarDays class="size-[18px]" aria-hidden="true" />
          </template>
        </Button>
        <Button
          v-if="options?.can_find_prospects && !isBd"
          size="md"
          :label="__('Find prospects')"
          :route="{ name: 'FindProspects' }"
        >
          <template #prefix>
            <LucideRadar class="size-[18px]" aria-hidden="true" />
          </template>
        </Button>
        <Button
          variant="solid"
          size="md"
          :label="__('New lead')"
          @click="showNew = true"
        >
          <template #prefix>
            <LucidePlus class="size-[18px]" aria-hidden="true" />
          </template>
        </Button>
      </template>
    </LayoutHeader>

    <div class="relative flex-1">
      <div class="flex w-full flex-col gap-4 px-4 pb-8 pt-4 md:px-8">
        <!-- the day's new leads; the reports bring their own figures -->
        <template v-if="isList && seesTeam">
          <!-- hidden quietly until the ERP site's TBO Smart counts it, and on a failed read -->
          <div
            v-if="!intakeData && intakeLoading"
            class="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3"
            aria-hidden="true"
          >
            <div
              v-for="i in 3"
              :key="i"
              class="h-[150px] animate-pulse rounded-xl bg-surface-gray-3"
            />
          </div>
          <LeadIntakeStrip v-else-if="intakeOn" :intake="intakeData!" />
        </template>

        <!-- the lists as pills, the reports as links beside them -->
        <nav
          class="flex flex-wrap items-center justify-between gap-3"
          :aria-label="__('Lead views')"
        >
          <!-- on a report: the reports as pills, and the way back to the lists -->
          <template v-if="isReport">
            <div class="max-w-full overflow-x-auto">
              <ViewTabs
                :model-value="view"
                :aria-label="__('Reports')"
                :options="reportTabs"
                @update:model-value="pickView($event as LeadTab)"
              />
            </div>
            <button
              type="button"
              class="rounded text-[13px] font-semibold text-brand-ink underline-offset-4 hover:text-brand-ink-hover hover:underline"
              @click="pickView(listHome)"
            >
              {{ __("Go to all leads") }} <span aria-hidden="true">→</span>
            </button>
          </template>
          <div v-else class="max-w-full overflow-x-auto">
            <ViewTabs
              :model-value="view"
              :aria-label="__('Which leads')"
              :options="listTabs"
              @update:model-value="pickView($event as LeadTab)"
            />
          </div>
          <div
            v-if="!isReport && reportTabs.length"
            class="flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px]"
          >
            <span class="font-medium text-ink-gray-6">{{
              __("Reports:")
            }}</span>
            <button
              v-for="tab in reportTabs"
              :key="tab.value"
              type="button"
              class="rounded font-semibold text-brand-ink underline-offset-4 hover:text-brand-ink-hover hover:underline"
              :class="view === tab.value && 'underline decoration-2'"
              :aria-current="view === tab.value ? 'page' : undefined"
              @click="pickView(tab.value)"
            >
              {{ tab.label }}
            </button>
          </div>
        </nav>

        <!-- the batch of calls for this slot; it replaces Call today for those who have it -->
        <TodaysCalls v-if="view === 'today'" ref="todayPanel" />

        <LeadsOverview
          v-else-if="view === 'overview'"
          ref="overviewPanel"
          @intake="takeOverviewIntake"
        />

        <!-- the Daily Sales Performance Report; only when the ERP site has it -->
        <LeadsDailyReport v-else-if="view === 'daily'" ref="dailyPanel" />

        <!-- management only: the ERP site decides who (System Manager or TBO Management) -->
        <template v-else-if="view === 'business'">
          <LeadsBusiness
            v-if="canViewBusiness"
            ref="businessPanel"
            :options="options"
          />
        </template>

        <!-- each person's commission on money collected, per project; what a person may see is decided on the ERP site -->
        <LeadsCommission
          v-else-if="view === 'commission'"
          ref="commissionPanel"
        />

        <!-- first messages the AI drafted, for a person to approve; only while Outreach is on -->
        <LeadsOutreach
          v-else-if="view === 'outreach'"
          ref="outreachPanel"
          :options="options"
        />

        <template v-else>
          <!-- every stage with leads in this list (its other filters kept), each picks the Stage filter -->
          <section
            v-if="stageCards.length"
            class="flex flex-col gap-3"
            :aria-label="__('Leads by stage')"
          >
            <h2 class="text-base font-semibold text-ink-gray-9">
              {{ __("By stage") }}
            </h2>
            <div
              class="grid grid-cols-2 gap-3 sm:grid-cols-[repeat(auto-fill,minmax(180px,1fr))]"
            >
              <StatTile
                v-for="card in stageCards"
                :key="card.value"
                compact
                :label="card.label"
                :value="card.count.toLocaleString()"
                :pressed="filters.stage === card.value"
                @click="filters.stage = card.value"
              />
            </div>
          </section>
          <!-- overdue, today, tomorrow, the week, later: a card lists its leads -->
          <FollowUpCards
            v-if="view === 'follow_up'"
            ref="followUpCards"
            v-model="filters.due"
            :owner="filters.owner"
          />

          <!-- overflow-clip, not hidden: it rounds the corners without becoming a scroll box,
               which would keep the bulk bar below from sticking -->
          <section
            class="overflow-clip rounded-xl border border-outline-gray-2 bg-surface-base"
            :aria-label="__('Leads')"
          >
            <!-- one toolbar: search, the filters people use most, the rest behind More filters -->
            <div
              class="flex flex-wrap items-center gap-2.5 border-b border-outline-gray-2 px-4 py-4 md:px-4"
              role="group"
              :aria-label="__('Filter the leads')"
            >
              <FormControl
                v-model="search"
                type="search"
                size="md"
                class="min-w-0 flex-[1_1_280px]"
                :aria-label="__('Search leads')"
                :placeholder="__('Search by name, company, email or phone')"
                autocomplete="off"
              >
                <template #prefix>
                  <LucideSearch
                    class="size-[18px] text-ink-gray-6"
                    aria-hidden="true"
                  />
                </template>
              </FormControl>
              <FormControl
                v-model="filters.stage"
                type="select"
                size="md"
                class="w-full sm:w-[150px]"
                :aria-label="__('Stage')"
                :options="stageOptions"
              />
              <FormControl
                v-if="!isBd"
                v-model="filters.owner"
                type="select"
                size="md"
                class="w-full sm:w-[150px]"
                :aria-label="__('Owner')"
                :options="ownerOptions"
              />
              <FormControl
                v-if="options?.can_filter_assigned_to"
                v-model="filters.assigned_to"
                type="select"
                size="md"
                class="w-full sm:w-44"
                :aria-label="__('Assigned to')"
                :options="assigneeOptions"
              />
              <FormControl
                v-if="isBd || view === 'mine'"
                v-model="filters.created_by"
                type="select"
                size="md"
                class="w-full sm:w-44"
                :aria-label="__('Created by')"
                :options="CREATED_BY"
              />
              <FormControl
                v-if="!isBd"
                v-model="filters.handed_over"
                type="select"
                size="md"
                class="w-full sm:w-44"
                :aria-label="__('Handed over')"
                :options="HANDED_OVER"
              />
              <FormControl
                v-if="view === 'called'"
                v-model="filters.called"
                type="select"
                size="md"
                class="w-full sm:w-40"
                :aria-label="__('Last called')"
                :options="LAST_CALLED"
              />
              <template v-if="hasFollowUpDate">
                <FormControl
                  v-model="followUpPick"
                  type="select"
                  size="md"
                  class="w-full sm:w-44"
                  :aria-label="__('Follow-up date')"
                  :options="FOLLOW_UP_DATES"
                />
                <FormControl
                  v-if="followUpPick === 'custom'"
                  v-model="followUpDay"
                  type="date"
                  size="md"
                  class="w-full sm:w-44"
                  :aria-label="__('Follow-up on')"
                  :placeholder="__('Pick a date')"
                />
              </template>
              <FormControl
                v-model="created"
                type="select"
                size="md"
                class="w-full sm:w-44"
                :aria-label="__('Created')"
                :options="CREATED"
              />
              <!-- a day on the calendar: the leads called, or created or worked on, that day -->
              <label
                class="relative inline-flex h-8 cursor-pointer items-center gap-1.5 rounded border border-outline-gray-2 bg-surface-white px-2.5 text-base text-ink-gray-8 focus-within:ring-2 focus-within:ring-outline-gray-4 hover:bg-surface-gray-2"
                :title="dayHint"
              >
                <LucideCalendarDays
                  class="size-4 shrink-0"
                  aria-hidden="true"
                />
                <span>{{ pickedDayLabel }}</span>
                <input
                  type="date"
                  class="absolute inset-0 cursor-pointer opacity-0"
                  :value="pickedDay"
                  :max="today"
                  :aria-label="dayHint"
                  @click="openDayPicker"
                  @change="pickDay(($event.target as HTMLInputElement).value)"
                />
              </label>
              <LeadCategoryFilters
                ref="productPanel"
                v-model="categories"
                class="w-full sm:w-[150px]"
                :options="options"
                :only="['product']"
                bare
              />
              <FormControl
                v-model="extra.source"
                type="select"
                size="md"
                class="w-full sm:w-[150px]"
                :aria-label="__('Source')"
                :options="choices(options?.sources, __('Any source'))"
              />
              <Button
                size="md"
                :label="
                  hiddenChips.length
                    ? __('More filters ({0})', String(hiddenChips.length))
                    : __('More filters')
                "
                :aria-expanded="showMore"
                @click="showMore = true"
              >
                <template #prefix>
                  <LucideSlidersHorizontal
                    class="size-[18px]"
                    aria-hidden="true"
                  />
                </template>
              </Button>
            </div>
            <div
              v-if="created === 'custom'"
              class="flex flex-wrap items-end gap-3 border-b border-outline-gray-2 px-4 py-3 md:px-4"
              role="group"
              :aria-label="__('Created between')"
            >
              <FormControl
                v-model="extra.from"
                type="date"
                class="w-40"
                :label="__('From')"
              />
              <FormControl
                v-model="extra.to"
                type="date"
                class="w-40"
                :label="__('To')"
              />
            </div>
            <!-- how many leads the list holds, then what narrows it beyond the toolbar, each one removable -->
            <div
              v-if="(data && !waitingForDates) || hasFilters"
              class="flex flex-wrap items-center gap-2 border-b border-outline-gray-2 px-4 py-3 md:px-4"
              role="group"
              :aria-label="__('Active filters')"
            >
              <p
                v-if="data && !waitingForDates"
                class="mr-2 whitespace-nowrap text-base font-semibold text-ink-gray-9"
                aria-live="polite"
              >
                <span class="font-mono text-lg font-bold tabular-nums">{{
                  data.total.toLocaleString()
                }}</span>
                {{ countText }}
              </p>
              <!-- on every tab: a manager picks the whole list in one go, not page by page -->
              <Button
                v-if="canCategorise && data && data.total && !waitingForDates"
                variant="ghost"
                :label="
                  allMatching
                    ? __('All selected')
                    : pickingAll
                    ? __('Selecting…')
                    : __('Select all')
                "
                :loading="pickingAll"
                :disabled="allMatching || data.total > EXPORT_MAX"
                :tooltip="
                  data.total > EXPORT_MAX
                    ? __(
                        'Narrow the list to {0} leads or fewer to select them all.',
                        EXPORT_MAX.toLocaleString()
                      )
                    : __(
                        'Select all {0} leads in this list, on every page',
                        data.total.toLocaleString()
                      )
                "
                @click="pickAll"
              >
                <template #prefix>
                  <LucideListChecks class="size-4" aria-hidden="true" />
                </template>
              </Button>
              <button
                v-for="chip in hiddenChips"
                :key="chip.key"
                type="button"
                class="inline-flex h-8 items-center gap-1.5 rounded-full border border-brand-soft-border bg-brand-soft px-3 text-sm font-medium text-brand-ink"
                :aria-label="__('Remove filter: {0}', chip.label)"
                @click="chip.remove()"
              >
                {{ chip.label }}
                <LucideX class="size-3.5" aria-hidden="true" />
              </button>
              <Button
                v-if="hasFilters"
                class="ml-auto"
                variant="ghost"
                :label="__('Clear all')"
                @click="clearFilters"
              />
              <!-- the list as it stands, as a spreadsheet: tab, filters and search -->
              <Button
                v-if="data && !waitingForDates"
                :class="hasFilters ? '' : 'ml-auto'"
                :label="exporting ? __('Exporting…') : __('Export')"
                :loading="exporting"
                :disabled="!data.total || data.total > EXPORT_MAX"
                :tooltip="
                  data.total > EXPORT_MAX
                    ? __(
                        'Narrow the list to {0} leads or fewer to export it.',
                        EXPORT_MAX.toLocaleString()
                      )
                    : __(
                        'Download these {0} leads as an Excel file',
                        data.total.toLocaleString()
                      )
                "
                @click="exportLeads"
              >
                <template #prefix>
                  <LucideDownload class="size-4" aria-hidden="true" />
                </template>
              </Button>
            </div>

            <!-- bulk actions on the leads picked; it stays at the top of the screen while the list
                 scrolls, so Send mail is in view after ticking a lead further down -->
            <div
              v-if="canCategorise && selected.size"
              class="sticky top-0 z-20 flex flex-wrap items-center gap-3 bg-surface-gray-10 px-4 py-2.5 text-[13px] text-ink-base shadow-md md:px-4"
            >
              <strong class="tabular-nums" aria-live="polite">{{
                allMatching
                  ? __("All {0} leads selected", listTotal.toLocaleString())
                  : __("{0} selected", String(selected.size))
              }}</strong>
              <!-- the whole page is ticked: offer every lead of the list, on every page -->
              <template v-if="allPicked && !allMatching && data">
                <button
                  v-if="data.total <= EXPORT_MAX"
                  type="button"
                  class="rounded font-semibold underline underline-offset-2 hover:no-underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight disabled:opacity-60"
                  :disabled="pickingAll"
                  @click="pickAll"
                >
                  {{
                    pickingAll
                      ? __("Selecting {0} leads…", listTotal.toLocaleString())
                      : __("Select all {0} leads", listTotal.toLocaleString())
                  }}
                </button>
                <span v-else class="text-ink-base/80">
                  {{
                    __(
                      "Narrow the list to {0} leads or fewer to select them all.",
                      EXPORT_MAX.toLocaleString()
                    )
                  }}
                </span>
              </template>
              <span class="flex-1" />
              <button
                type="button"
                :class="BULK_BUTTON"
                :disabled="selected.size !== 2"
                :title="
                  selected.size === 2 ? '' : __('Pick the two leads to merge.')
                "
                @click="showMerge = true"
              >
                <LucideMerge class="size-4" aria-hidden="true" />
                {{ __("Merge") }}
              </button>
              <button
                type="button"
                :class="BULK_BUTTON"
                @click="showMail = true"
              >
                <LucideMail class="size-4" aria-hidden="true" />
                {{ __("Send mail") }}
              </button>
              <button
                v-if="canAssign"
                type="button"
                :class="BULK_BUTTON"
                @click="assign([...selected])"
              >
                <LucideUserPlus class="size-4" aria-hidden="true" />
                {{ __("Assign to") }}
              </button>
              <button
                type="button"
                :class="BULK_BUTTON"
                @click="showBulkEdit = true"
              >
                <LucidePencil class="size-4" aria-hidden="true" />
                {{ __("Bulk edit") }}
              </button>
              <button
                type="button"
                :class="BULK_BUTTON"
                @click="clearSelection"
              >
                {{ __("Clear") }}
              </button>
            </div>

            <LeadCopyNotice
              v-if="data?.from_copy"
              class="mb-3"
              list
              :copied-at="data.copied_at"
              :loading="leads.loading"
              @retry="leads.reload()"
            />
            <TaskyState
              v-if="waitingForDates"
              class="py-10"
              :icon="LucideCalendarRange"
              :title="__('Pick both dates')"
              :message="
                __('Choose a from and a to date to see the leads created then.')
              "
            />
            <TaskyState
              v-else-if="leads.error && !data"
              class="py-10"
              error
              :icon="LucideCircleAlert"
              :title="__('Couldn\'t load the leads')"
              :message="
                errorText(
                  leads.error,
                  __('Check your connection and try again.')
                )
              "
            >
              <Button :label="__('Try again')" @click="leads.reload()" />
            </TaskyState>

            <!-- loading: the rows' shape is known -->
            <div v-else-if="!data" aria-busy="true" :aria-label="__('Loading')">
              <div
                v-for="i in 6"
                :key="i"
                class="flex h-14 items-center gap-3 border-b border-outline-gray-1 px-5 last:border-b-0"
              >
                <div
                  class="size-[38px] animate-pulse rounded-full bg-surface-gray-3"
                />
                <div class="flex flex-1 flex-col gap-2">
                  <div
                    class="h-3.5 w-1/4 animate-pulse rounded bg-surface-gray-3"
                  />
                  <div
                    class="h-3 w-1/3 animate-pulse rounded bg-surface-gray-3"
                  />
                </div>
                <div
                  class="h-6 w-24 animate-pulse rounded-full bg-surface-gray-3"
                />
              </div>
            </div>

            <TaskyState
              v-else-if="!data.total && (hasFilters || view !== 'all')"
              class="py-10"
              :icon="LucideSearchX"
              :title="__('No leads match this view')"
              :message="__('Try another tab or clear your search.')"
            >
              <Button :label="__('Show all leads')" @click="showAll" />
            </TaskyState>

            <TaskyState
              v-else-if="!data.total"
              class="py-10"
              :icon="LucideUserPlus"
              :title="__('No leads yet')"
              :message="
                __(
                  'Leads you can see on the ERP site show up here. Add the first one when someone shows interest.'
                )
              "
            >
              <Button
                variant="solid"
                :label="__('New lead')"
                @click="showNew = true"
              />
            </TaskyState>

            <template v-else>
              <div class="overflow-x-auto" :aria-busy="leads.loading">
                <table class="w-full text-[13px]" :aria-label="__('Leads')">
                  <thead>
                    <tr :class="TH_ROW">
                      <th
                        v-if="canCategorise"
                        scope="col"
                        class="w-11 pl-4 md:pl-4"
                      >
                        <Checkbox
                          :model-value="allPicked"
                          :label="__('Select all leads on this page')"
                          class="[&_label]:sr-only"
                          @update:model-value="(on) => pickPage(!!on)"
                        />
                      </th>
                      <th scope="col" class="px-3 first:pl-4 md:first:pl-4">
                        {{ __("Lead") }}
                      </th>
                      <th scope="col" class="hidden px-3 md:table-cell">
                        {{ __("Stage") }}
                      </th>
                      <th scope="col" class="hidden px-3 xl:table-cell">
                        {{ __("Score") }}
                      </th>
                      <th scope="col" class="hidden px-3 md:table-cell">
                        {{ __("Owner") }}
                      </th>
                      <th
                        v-if="showAssigned"
                        scope="col"
                        class="hidden px-3 lg:table-cell"
                      >
                        {{ __("Assigned to") }}
                      </th>
                      <th scope="col" class="hidden px-3 lg:table-cell">
                        {{ __("Product") }}
                      </th>
                      <th
                        v-if="showSource"
                        scope="col"
                        class="hidden px-3 lg:table-cell"
                      >
                        {{ __("Source") }}
                      </th>
                      <th scope="col" class="hidden px-3 lg:table-cell">
                        {{ __("Last call") }}
                      </th>
                      <th scope="col" class="hidden px-3 lg:table-cell">
                        {{ __("Next follow-up") }}
                      </th>
                      <th scope="col" class="hidden px-3 2xl:table-cell">
                        {{ __("Updated") }}
                      </th>
                      <th scope="col" class="pr-4 text-right md:pr-4">
                        <span class="sr-only md:not-sr-only">{{
                          __("Actions")
                        }}</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr
                      v-for="row in data.rows"
                      :key="row.name"
                      class="cursor-pointer border-b border-outline-gray-1 text-ink-gray-8 last:border-b-0"
                      :class="
                        selected.has(row.name)
                          ? 'bg-brand-soft/60'
                          : 'hover:bg-surface-gray-1'
                      "
                      @click="onRowClick($event, row)"
                    >
                      <td
                        v-if="canCategorise"
                        class="w-11 py-3 pl-4 align-middle md:pl-4"
                        @click.stop
                      >
                        <Checkbox
                          :model-value="selected.has(row.name)"
                          :label="__('Select {0}', row.lead_name || row.name)"
                          class="[&_label]:sr-only"
                          @update:model-value="(on) => pickRow(row, !!on)"
                        />
                      </td>
                      <td
                        class="min-w-64 px-3 py-3 align-middle first:pl-4 md:first:pl-4"
                      >
                        <div class="flex min-w-0 items-center gap-3">
                          <PersonAvatar
                            :name="row.lead_name || row.name"
                            size="md"
                            neutral
                          />
                          <div class="flex min-w-0 flex-col gap-0.5">
                            <router-link
                              :to="{
                                name: 'Lead',
                                params: { leadId: row.name },
                              }"
                              class="truncate rounded font-semibold text-ink-gray-9 hover:text-brand-ink"
                              :title="row.lead_name || row.name"
                              >{{ row.lead_name || row.name }}</router-link
                            >
                            <span
                              class="flex min-w-0 flex-wrap items-center gap-x-1.5 text-[12px] text-ink-gray-6"
                            >
                              <template
                                v-for="(part, index) in rowDetails(row)"
                                :key="part.key"
                              >
                                <span v-if="index" aria-hidden="true">·</span>
                                <span
                                  :class="{
                                    truncate: part.truncate,
                                    'tabular-nums': part.numbers,
                                  }"
                                >
                                  <span v-if="part.sr" class="sr-only">{{
                                    part.sr
                                  }}</span>
                                  {{ part.text }}
                                </span>
                              </template>
                            </span>
                          </div>
                        </div>
                        <!-- on a phone the columns fold in under the name -->
                        <div
                          class="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 pl-[42px] md:hidden"
                        >
                          <span
                            v-if="row.tbo_stage"
                            :class="[
                              PILL,
                              stagePillClass(options, row.tbo_stage),
                            ]"
                          >
                            <component
                              :is="stageIcon(row.tbo_stage)"
                              v-if="stageIcon(row.tbo_stage)"
                              class="size-3.5"
                              aria-hidden="true"
                            />
                            <i
                              v-else
                              class="size-1.5 rounded-full bg-current"
                              aria-hidden="true"
                            />
                            {{ stageLabel(options, row.tbo_stage) }}
                          </span>
                          <span
                            v-if="followUp(row).text"
                            class="text-xs font-medium tabular-nums"
                            :class="followUp(row).ink"
                            >{{ followUp(row).text }}</span
                          >
                          <span class="text-xs text-ink-gray-6">{{
                            ownerOf(row)
                          }}</span>
                          <span
                            v-if="row.assigned_to?.length"
                            class="text-xs text-ink-gray-6"
                            >{{
                              __("Assigned to {0}", row.assigned_to.join(", "))
                            }}</span
                          >
                        </div>
                        <div
                          v-if="
                            createdNotOwned(row) ||
                            quiet.get(row.name) ||
                            statuses.get(row.name)
                          "
                          class="mt-2 flex flex-wrap items-center gap-1.5 pl-[42px]"
                        >
                          <!-- one they created and handed on: they read it, its owner works it -->
                          <TaskyBadge
                            v-if="createdNotOwned(row)"
                            :icon="LucideUserPlus"
                            :label="__('Created by you')"
                            :title="
                              __(
                                'You created this lead; {0} owns it now',
                                row.owner_name || row.lead_owner || ''
                              )
                            "
                            class="font-normal"
                          />
                          <!-- gone quiet: no activity for longer than its department allows -->
                          <TaskyBadge
                            v-if="quiet.get(row.name)"
                            tone="warning"
                            :icon="LucideClock"
                            :label="
                              __(
                                'No activity {0} days',
                                String(quiet.get(row.name))
                              )
                            "
                            class="font-normal tabular-nums"
                          />
                          <!-- where it stands with the client: the proposal or quotation -->
                          <TaskyBadge
                            v-if="statuses.get(row.name)"
                            :label="statuses.get(row.name)!.label"
                            :tone="statuses.get(row.name)!.tone"
                            :title="statuses.get(row.name)!.title"
                            class="font-normal tabular-nums"
                          />
                        </div>
                      </td>
                      <td class="hidden px-3 py-3 align-middle md:table-cell">
                        <span
                          v-if="row.tbo_stage"
                          :class="[
                            PILL,
                            stagePillClass(options, row.tbo_stage),
                          ]"
                        >
                          <component
                            :is="stageIcon(row.tbo_stage)"
                            v-if="stageIcon(row.tbo_stage)"
                            class="size-3.5"
                            aria-hidden="true"
                          />
                          <i
                            v-else
                            class="size-1.5 rounded-full bg-current"
                            aria-hidden="true"
                          />
                          {{ stageLabel(options, row.tbo_stage) }}
                        </span>
                      </td>
                      <td class="hidden px-3 py-3 align-middle xl:table-cell">
                        <span
                          v-if="row.score !== null && row.score !== undefined"
                          class="flex items-center gap-2"
                          :title="__('Lead score')"
                        >
                          <strong
                            class="w-[22px] tabular-nums text-ink-gray-9"
                            >{{ row.score }}</strong
                          >
                          <span
                            class="h-1.5 w-14 overflow-hidden rounded-full bg-surface-gray-3"
                            aria-hidden="true"
                          >
                            <span
                              class="block h-full rounded-full"
                              :class="scoreBand(row.score).fill"
                              :style="{
                                width: `${Math.min(
                                  Math.max(row.score, 0),
                                  100
                                )}%`,
                              }"
                            />
                          </span>
                          <span
                            class="text-xs font-semibold"
                            :class="scoreBand(row.score).ink"
                            >{{ scoreBand(row.score).label }}</span
                          >
                        </span>
                      </td>
                      <td class="hidden px-3 py-3 align-middle md:table-cell">
                        <span class="flex min-w-0 max-w-44 items-center gap-2">
                          <PersonAvatar
                            v-if="row.lead_owner"
                            :name="ownerOf(row)"
                            size="md"
                          />
                          <span
                            class="truncate"
                            :class="!row.lead_owner && 'text-ink-gray-6'"
                            >{{ ownerOf(row) }}</span
                          >
                        </span>
                      </td>
                      <td
                        v-if="showAssigned"
                        class="hidden max-w-44 truncate px-3 py-3 align-middle lg:table-cell"
                        :class="!row.assigned_to?.length && 'text-ink-gray-6'"
                        :title="row.assigned_to?.join(', ') || undefined"
                      >
                        {{ row.assigned_to?.join(", ") || __("Not assigned") }}
                      </td>
                      <td
                        class="hidden max-w-40 truncate px-3 py-3 align-middle lg:table-cell"
                        :class="!row.product && 'text-ink-gray-6'"
                      >
                        {{ row.product || __("Not set") }}
                      </td>
                      <td
                        v-if="showSource"
                        class="hidden max-w-40 truncate px-3 py-3 align-middle lg:table-cell"
                        :class="!row.source && 'text-ink-gray-6'"
                        :title="row.source || undefined"
                      >
                        {{ row.source || __("Not set") }}
                      </td>
                      <td class="hidden px-3 py-3 align-middle lg:table-cell">
                        <div class="flex flex-col items-start gap-1">
                          <TaskyBadge
                            v-if="lastCall(row)"
                            :label="lastCall(row)!.label"
                            :tone="lastCall(row)!.tone"
                            :icon="lastCall(row)!.icon"
                            :title="__('Last call')"
                            class="font-normal tabular-nums"
                          />
                          <span v-else class="text-ink-gray-6">{{
                            __("Never")
                          }}</span>
                          <span
                            v-if="row.call_count"
                            class="text-xs tabular-nums text-ink-gray-6"
                            :title="__('Calls made to this lead')"
                            >{{
                              row.call_count === 1
                                ? __("1 call")
                                : __("{0} calls", String(row.call_count))
                            }}</span
                          >
                        </div>
                      </td>
                      <td class="hidden px-3 py-3 align-middle lg:table-cell">
                        <span
                          class="inline-flex items-center gap-1.5 whitespace-nowrap text-[12px] font-medium tabular-nums"
                          :class="followUp(row).ink"
                        >
                          <span
                            v-if="followUp(row).tag"
                            class="rounded-md px-[7px] py-0.5 text-[11px] font-bold"
                            :class="followUp(row).tagBg"
                            >{{ followUp(row).tag }}</span
                          >
                          {{ followUp(row).text || __("No follow-up") }}
                        </span>
                      </td>
                      <td
                        class="hidden whitespace-nowrap px-3 py-3 align-middle text-[12px] text-ink-gray-6 2xl:table-cell"
                      >
                        <time
                          v-if="row.modified"
                          :datetime="row.modified"
                          :title="
                            dayjs(row.modified).format('D MMM YYYY, h:mm a')
                          "
                          >{{ dayjs(row.modified).fromNow() }}</time
                        >
                      </td>
                      <td class="py-3 pr-4 align-middle md:pr-4" @click.stop>
                        <span class="flex items-center justify-end gap-1">
                          <Tooltip
                            v-if="options?.can_call && row.mobile_no"
                            :text="__('Rings your phone first, then the lead')"
                          >
                            <button
                              type="button"
                              class="grid size-9 place-items-center rounded-[10px] border border-brand-soft-border bg-brand-soft text-brand-ink transition-colors hover:border-brand disabled:opacity-60"
                              :aria-label="
                                __('Call {0}', row.lead_name || row.name)
                              "
                              :disabled="!!placing"
                              @click="
                                placeCall({
                                  lead: row.name,
                                  lead_name: row.lead_name || row.name,
                                  company: row.company_name,
                                  phone: row.mobile_no,
                                  number: null,
                                })
                              "
                            >
                              <LoadingIndicator
                                v-if="placing?.lead === row.name"
                                class="size-4"
                              />
                              <LucidePhone
                                v-else
                                class="size-4"
                                aria-hidden="true"
                              />
                            </button>
                          </Tooltip>
                          <Dropdown :options="rowActions(row)" align="end">
                            <button
                              type="button"
                              class="grid size-9 place-items-center rounded-[10px] text-ink-gray-7 transition-colors hover:bg-surface-gray-3"
                              :aria-label="
                                __(
                                  'More actions for {0}',
                                  row.lead_name || row.name
                                )
                              "
                            >
                              <LucideEllipsis
                                class="size-[18px]"
                                aria-hidden="true"
                              />
                            </button>
                          </Dropdown>
                        </span>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <nav
                class="flex flex-wrap items-center justify-between gap-3 border-t border-outline-gray-2 px-4 py-3.5 text-[13px] text-ink-gray-6 md:px-4"
                :aria-label="__('Pages')"
              >
                <span class="tabular-nums" aria-live="polite">
                  {{ __("Showing") }}
                  <strong class="text-ink-gray-9">{{ rangeText }}</strong>
                  {{ __("leads") }}
                </span>
                <div class="flex gap-2">
                  <Button
                    size="md"
                    :label="__('Previous')"
                    :disabled="page === 1 || leads.loading"
                    @click="page--"
                  >
                    <template #prefix>
                      <LucideChevronLeft class="size-4" aria-hidden="true" />
                    </template>
                  </Button>
                  <Button
                    size="md"
                    :label="__('Next')"
                    :disabled="page >= pageCount || leads.loading"
                    @click="page++"
                  >
                    <template #suffix>
                      <LucideChevronRight class="size-4" aria-hidden="true" />
                    </template>
                  </Button>
                </div>
              </nav>
            </template>
          </section>
        </template>
      </div>
    </div>

    <Dialog v-model:open="showMore" :title="__('More filters')" size="2xl">
      <div class="flex flex-col gap-4">
        <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <FormControl
            v-model="filters.segment"
            type="select"
            :label="__('Segment')"
            :options="choices(options?.segments, __('Any segment'))"
          />
          <FormControl
            v-if="departmentFilter.length"
            v-model="filters.department"
            type="select"
            :label="__('Department')"
            :options="departmentFilter"
          />
        </div>
        <LeadCategoryFilters
          ref="categoryPanel"
          v-model="categories"
          :options="options"
          :except="['product']"
        />
      </div>
      <template #actions="{ close }">
        <div class="flex justify-end gap-2">
          <Button
            v-if="hasFilters"
            :label="__('Clear all')"
            @click="clearFilters"
          />
          <Button variant="solid" :label="__('Show leads')" @click="close" />
        </div>
      </template>
    </Dialog>

    <LeadFormDialog v-model:open="showNew" @saved="openLead" />
    <MergeLeadsDialog
      v-if="selected.size === 2"
      v-model:open="showMerge"
      :first="[...selected][0]"
      :second="[...selected][1]"
      @merged="mergedLeads"
    />
    <LeadEmailDialog
      v-model:open="showMail"
      :leads="[...pickedRows.values()]"
      @sent="clearSelection"
      @email-added="emailAdded"
    />
    <LeadBulkEditDialog
      v-model:open="showBulkEdit"
      :leads="[...selected]"
      @saved="bulkEdited"
    />
    <LeadAssignDialog
      v-model:open="showAssign"
      :leads="assigning"
      @saved="assigned"
    />
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import PersonAvatar from "@/components/PersonAvatar.vue";
import StatTile from "@/components/StatTile.vue";
import ViewTabs from "@/components/ViewTabs.vue";
import TaskyBadge from "@/components/TaskyBadge.vue";
import TaskyState from "@/components/TaskyState.vue";
import LeadCopyNotice from "./LeadCopyNotice.vue";
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { watchDebounced } from "@vueuse/core";
import {
  Button,
  call,
  Checkbox,
  createResource,
  dayjs,
  Dialog,
  Dropdown,
  FormControl,
  LoadingIndicator,
  toast,
  Tooltip,
} from "frappe-ui";
import { computed, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import LucideCalendarDays from "~icons/lucide/calendar-days";
import LucideCalendarRange from "~icons/lucide/calendar-range";
import LucideChevronLeft from "~icons/lucide/chevron-left";
import LucideChevronRight from "~icons/lucide/chevron-right";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideClock from "~icons/lucide/clock";
import LucideDownload from "~icons/lucide/download";
import LucideEllipsis from "~icons/lucide/ellipsis";
import LucideExternalLink from "~icons/lucide/external-link";
import LucideSquareArrowOutUpRight from "~icons/lucide/square-arrow-out-up-right";
import LucidePhone from "~icons/lucide/phone";
import LucidePlus from "~icons/lucide/plus";
import LucideRadar from "~icons/lucide/radar";
import LucideRefreshCw from "~icons/lucide/refresh-cw";
import LucideListChecks from "~icons/lucide/list-checks";
import LucideMail from "~icons/lucide/mail";
import LucideMerge from "~icons/lucide/merge";
import LucidePencil from "~icons/lucide/pencil";
import LucideSearch from "~icons/lucide/search";
import LucideSlidersHorizontal from "~icons/lucide/sliders-horizontal";
import LucideSearchX from "~icons/lucide/search-x";
import LucideUserPlus from "~icons/lucide/user-plus";
import LucideX from "~icons/lucide/x";
import LeadCategoryFilters from "./LeadCategoryFilters.vue";
import LeadEmailDialog from "./LeadEmailDialog.vue";
import LeadFormDialog from "./LeadFormDialog.vue";
import LeadAssignDialog from "./LeadAssignDialog.vue";
import LeadBulkEditDialog from "./LeadBulkEditDialog.vue";
import MergeLeadsDialog from "./MergeLeadsDialog.vue";
import FollowUpCards from "./FollowUpCards.vue";
import LeadIntakeStrip from "./LeadIntakeStrip.vue";
import LeadsBusiness from "./LeadsBusiness.vue";
import LeadsCommission from "./LeadsCommission.vue";
import LeadsOutreach from "./LeadsOutreach.vue";
import LeadsDailyReport from "./LeadsDailyReport.vue";
import LeadsOverview from "./LeadsOverview.vue";
import TodaysCalls from "./TodaysCalls.vue";
import { batchesOn, OUTCOMES } from "./callBatches";
import { placeCall, placing } from "./callBox";
import { REPLY_LOOK, type ReplyClass } from "./outreach";
import {
  categoryLabel,
  choices,
  clientStatus,
  departmentLabel,
  lastCall,
  LEAD_VIEWS,
  loadLeadOptions,
  leadOptions,
  METRIC_LABELS,
  ownerName,
  salespersonChoices,
  stageIcon,
  scoreBand,
  stageLabel,
  stagePillClass,
  staleLeads,
  usableDepartments,
  type LeadIntake,
  type StaleLead,
  type LeadCategories,
  type LeadOptions,
  type LeadRow,
  type LeadMetric,
  type LeadView,
} from "./leads";

const PAGE_LENGTH = 20;
// the Overview comes first and is where the page opens (docs/leads.md)
// and the Daily report sits next to it, once the ERP site has it
type LeadTab =
  | LeadView
  | "overview"
  | "daily"
  | "business"
  | "today"
  | "outreach"
  | "commission";
const TABS: { value: LeadTab; label: string }[] = [
  { value: "today", label: __("Today's calls") },
  { value: "overview", label: __("Overview") },
  { value: "daily", label: __("Daily report") },
  { value: "outreach", label: __("Outreach") },
  { value: "commission", label: __("Commission") },
  { value: "business", label: __("Business") },
  ...LEAD_VIEWS,
];
// what a BD may open; Commission is their own, the ERP site shows them nobody else's
// the team's figures, closed to a Division Sales User (docs/companies.md)
const TEAM_TABS: LeadTab[] = ["overview", "business"];
const BD_TABS: LeadTab[] = [
  "today",
  "call_today",
  "mine",
  "follow_up",
  "called",
  "commission",
];
const PERIOD_LABELS: Record<string, string> = {
  today: __("today"),
  yesterday: __("yesterday"),
  week: __("this week"),
  month: __("this month"),
  quarter: __("this quarter"),
};
// the Created filter: every lead created in the period, imports included (the ERP site's "new"
// metric; "intake", which leaves imports out, is for the intake strip's links only)
const CREATED = [
  { label: __("Any created date"), value: "" },
  { label: __("Created today"), value: "today" },
  { label: __("Created yesterday"), value: "yesterday" },
  { label: __("Created this week"), value: "week" },
  { label: __("Created this month"), value: "month" },
  { label: __("Created between…"), value: "custom" },
];
const CREATED_PERIODS = CREATED.map((c) => c.value).filter(Boolean);
const overviewPanel = ref<InstanceType<typeof LeadsOverview> | null>(null);
const dailyPanel = ref<InstanceType<typeof LeadsDailyReport> | null>(null);
const todayPanel = ref<InstanceType<typeof TodaysCalls> | null>(null);
const businessPanel = ref<InstanceType<typeof LeadsBusiness> | null>(null);
const outreachPanel = ref<InstanceType<typeof LeadsOutreach> | null>(null);
const commissionPanel = ref<InstanceType<typeof LeadsCommission> | null>(null);
const followUpCards = ref<InstanceType<typeof FollowUpCards> | null>(null);

const authStore = useAuthStore();
const route = useRoute();
const router = useRouter();
const showNew = ref(false);

function queryValue(key: string) {
  const value = route.query[key];
  return typeof value === "string" ? value : "";
}

// a salesperson whose department hands out call batches opens on them, anyone else on
// the Overview
function defaultTab(): LeadTab {
  const loaded = leadOptions.data as LeadOptions | undefined;
  // a BD never opens on the team's figures; before the options arrive they get Today's calls
  // a Presales Executive has no Today's calls: a BD among them starts on their own leads
  const today = authStore.hideTodaysCalls ? "mine" : "today";
  if (authStore.isSalesBd && (!loaded || !loaded.departments)) return today;
  if (loaded?.is_bd ?? authStore.isSalesBd)
    return batchesOn(loaded) ? today : "call_today";
  if (
    authStore.isSalesEmployee &&
    batchesOn(loaded) &&
    !authStore.hideTodaysCalls
  )
    return "today";
  return authStore.isDivisionSalesUser ? "all" : "overview";
}

function queryView(): LeadTab {
  const value = queryValue("view");
  // an old ?view=today link from a Presales Executive opens their usual tab
  return TABS.some((v) => v.value === value) &&
    !(value === "today" && authStore.hideTodaysCalls)
    ? (value as LeadTab)
    : defaultTab();
}

function queryPage() {
  return Math.max(Math.floor(Number(queryValue("page"))) || 1, 1);
}

// the view, search, filters and page live in the URL, so a view can be shared
const view = ref<LeadTab>(queryView());
// a list of leads, not one of the two report tabs
const isList = computed(
  () =>
    view.value !== "overview" &&
    view.value !== "daily" &&
    view.value !== "today" &&
    view.value !== "business" &&
    view.value !== "outreach" &&
    view.value !== "commission"
);
const search = ref(queryValue("q"));
// what the list is searched for: the box, once typing pauses
const appliedSearch = ref(search.value);
watchDebounced(search, (q) => (appliedSearch.value = q), { debounce: 300 });
const filters = reactive({
  stage: queryValue("stage"),
  owner: queryValue("owner"),
  assigned_to: queryValue("assigned_to"),
  segment: queryValue("segment"),
  department: queryValue("department"),
  // "me": only the leads they created, whoever owns them now
  created_by: queryValue("created_by"),
  // "yes": only the leads handed over from another department
  handed_over: queryValue("handed_over"),
  // the Called tab: when the lead was last called
  called: queryValue("called"),
  // the Follow-up card picked: when the follow-ups are due ("" overdue and today)
  due: queryValue("due"),
  // Follow-up and My leads: when the earliest open follow-up falls: today, tomorrow, week,
  // month, or one day (YYYY-MM-DD); "custom" while that day is still being picked
  follow_up_date: queryValue("follow_up_date"),
});
// the tabs with the follow-up date; the API sends it for these only too
const hasFollowUpDate = computed(
  () => view.value === "follow_up" || view.value === "mine"
);
// a card and the date are two ways to pick the same list: picking one drops the other
watch(
  () => filters.due,
  (due) => {
    if (due) filters.follow_up_date = "";
  }
);
watch(
  () => filters.follow_up_date,
  (day) => {
    if (day) filters.due = "";
  }
);
const FOLLOW_UP_DATES = [
  { label: __("Any follow-up date"), value: "" },
  { label: __("Today"), value: "today" },
  { label: __("Tomorrow"), value: "tomorrow" },
  { label: __("This week"), value: "week" },
  { label: __("This month"), value: "month" },
  { label: __("Pick a date"), value: "custom" },
];
const isDay = (value: string) => /^\d{4}-\d{2}-\d{2}$/.test(value);
// a day in the URL (an older link, or one picked) shows as "Pick a date" with that day
const followUpPick = computed({
  get: () =>
    isDay(filters.follow_up_date) ? "custom" : filters.follow_up_date,
  set: (value: string) => (filters.follow_up_date = value),
});
const followUpDay = computed({
  get: () => (isDay(filters.follow_up_date) ? filters.follow_up_date : ""),
  set: (value: string) => (filters.follow_up_date = value || "custom"),
});
/** The follow-up days the Follow-up date keeps: [from, to] as YYYY-MM-DD, or nulls. */
function followUpRange(value: string): [string | null, string | null] {
  if (isDay(value)) return [value, value];
  const today = dayjs();
  const day = (d: typeof today) => d.format("YYYY-MM-DD");
  if (value === "today") return [day(today), day(today)];
  if (value === "tomorrow")
    return [day(today.add(1, "day")), day(today.add(1, "day"))];
  if (value === "week")
    return [day(today.startOf("week")), day(today.endOf("week"))];
  if (value === "month")
    return [day(today.startOf("month")), day(today.endOf("month"))];
  return [null, null];
}
const CREATED_BY = [
  { label: __("All my leads"), value: "" },
  { label: __("Created by me"), value: "me" },
];
const HANDED_OVER = [
  { label: __("Any lead"), value: "" },
  { label: __("Handed over"), value: "yes" },
];
const LAST_CALLED = [
  { label: __("Any time"), value: "" },
  { label: __("Today"), value: "today" },
  { label: __("Yesterday"), value: "yesterday" },
  { label: __("This week"), value: "week" },
  { label: __("This month"), value: "month" },
];
/** The days the Called tab's "Last called" keeps: [from, to] as YYYY-MM-DD, or nulls. */
function calledRange(value: string): [string | null, string | null] {
  const today = dayjs();
  const day = (d: typeof today) => d.format("YYYY-MM-DD");
  if (value === "today") return [day(today), day(today)];
  if (value === "yesterday")
    return [day(today.subtract(1, "day")), day(today.subtract(1, "day"))];
  if (value === "week") return [day(today.startOf("week")), day(today)];
  if (value === "month") return [day(today.startOf("month")), day(today)];
  return [null, null];
}
// Industry, State, District, Organisation size and Last call: each any of its values, kept in the
// URL as repeated keys (?industry=Resorts&industry=Hotels…)
const CATEGORY_KEYS = [
  "industry",
  "state",
  "district",
  "org_size",
  "product",
  "last_call_result",
  "last_reply_class",
] as const;
function queryList(key: string) {
  const value = route.query[key];
  return (Array.isArray(value) ? value : [value]).filter(
    (v): v is string => typeof v === "string" && !!v
  );
}
function queryCategories(): LeadCategories {
  return Object.fromEntries(
    CATEGORY_KEYS.map((key) => [key, queryList(key)])
  ) as unknown as LeadCategories;
}
const categories = ref<LeadCategories>(queryCategories());
const categoryPanel = ref<InstanceType<typeof LeadCategoryFilters> | null>(
  null
);
const productPanel = ref<InstanceType<typeof LeadCategoryFilters> | null>(null);
// the toolbar's Product and the filters in More filters count the same leads
function reloadCategories() {
  categoryPanel.value?.reload();
  productPanel.value?.reload();
}
const showMore = ref(false);
const hasCategories = computed(() =>
  CATEGORY_KEYS.some((key) => categories.value[key].length)
);
const emptyCategories = (): LeadCategories => ({
  industry: [],
  state: [],
  district: [],
  org_size: [],
  product: [],
  last_call_result: [],
  last_reply_class: [],
});

// managers pick many leads and edit them at once; a Division Admin is a Sales
// Manager on the ERP site, which checks it again
const canCategorise = computed(
  () =>
    (authStore.isManager || authStore.isActiveDivisionAdmin) &&
    !!options.value?.org_sizes
);
const canAssign = computed(
  () => canCategorise.value && !!options.value?.can_assign_leads
);
// the rows themselves are kept, not only their names: Send mail needs each lead's email,
// and a lead picked on another page isn't in `data` any more
const pickedRows = ref(new Map<string, LeadRow>());
const selected = computed(() => new Set(pickedRows.value.keys()));
const showBulkEdit = ref(false);
const showMerge = ref(false);
const showMail = ref(false);
function clearSelection() {
  pickedRows.value = new Map();
}
// set, never flipped: frappe-ui's Checkbox reports one click twice (its defineModel and an
// explicit emit), and a flip would pick the lead and let it go again
function pickRow(row: LeadRow, on: boolean) {
  const next = new Map(pickedRows.value);
  if (on) next.set(row.name, row);
  else next.delete(row.name);
  pickedRows.value = next;
}
const allPicked = computed(
  () =>
    !!data.value?.rows.length &&
    data.value.rows.every((r) => selected.value.has(r.name))
);
// the header box picks every lead on this page, or lets them all go
function pickPage(on: boolean) {
  const next = new Map(pickedRows.value);
  (data.value?.rows ?? []).forEach((row) =>
    on ? next.set(row.name, row) : next.delete(row.name)
  );
  pickedRows.value = next;
}
// every lead of the list under its tab, filters and search; read like Export, so it holds
// at most EXPORT_MAX
const listTotal = computed(() => data.value?.total ?? 0);
// every lead of the list is picked: the page's rows when it is all on one page
const onOnePage = computed(
  () => listTotal.value <= (data.value?.rows.length ?? 0)
);
const allMatching = computed(
  () =>
    !!listTotal.value &&
    (onOnePage.value ? allPicked.value : selected.value.size >= listTotal.value)
);
const pickingAll = ref(false);
async function pickAll() {
  if (pickingAll.value) return;
  // nothing to fetch: the list is the page
  if (onOnePage.value) {
    const next = new Map(pickedRows.value);
    (data.value?.rows ?? []).forEach((row) => next.set(row.name, row));
    pickedRows.value = next;
    return;
  }
  pickingAll.value = true;
  try {
    const rows: LeadRow[] = await call(
      "helpdesk.api.leads.pick_all_leads",
      listFilters()
    );
    pickedRows.value = new Map(rows.map((row) => [row.name, row]));
  } catch (e) {
    toast.error(errorText(e, __("Couldn't select all the leads. Try again.")));
  } finally {
    pickingAll.value = false;
  }
}
// an email saved from Send mail: the picked row carries it, and the list shows it
function emailAdded(name: string, email: string) {
  const row = pickedRows.value.get(name);
  if (row) {
    const next = new Map(pickedRows.value);
    next.set(name, { ...row, email_id: email });
    pickedRows.value = next;
  }
  leads.reload();
}
// Assign to: the leads picked, or one from its row's menu
const showAssign = ref(false);
const assigning = ref<string[]>([]);
function assign(names: string[]) {
  assigning.value = names;
  showAssign.value = true;
}
function assigned() {
  leads.reload();
  clearSelection();
}

function bulkEdited() {
  leads.reload();
  reloadCategories();
  leadOptions.reload();
  clearSelection();
}

function mergedLeads() {
  leads.reload();
  reloadCategories();
  clearSelection();
}

// set by a number on the Overview: the leads it counts, and its period
function queryExtra() {
  return {
    source: queryValue("source"),
    temperature: queryValue("temperature"),
    metric: queryValue("metric"),
    period: queryValue("period"),
    from: queryValue("from"),
    to: queryValue("to"),
  };
}
const extra = reactive(queryExtra());
// what the Overview opened this list with, each one removable
const extraChips = computed(() => {
  const chips: { key: string; label: string; remove: () => void }[] = [];
  // the Created select shows its own; any other figure (a quarter's new leads too) is a chip
  if (extra.metric && !created.value && !pickedDay.value) {
    const label = METRIC_LABELS[extra.metric as LeadMetric] || extra.metric;
    const when =
      extra.period === "custom" && extra.from && extra.to
        ? `${dayjs(extra.from).format("D MMM")} – ${dayjs(extra.to).format(
            "D MMM"
          )}`
        : PERIOD_LABELS[extra.period || "month"];
    chips.push({
      key: "metric",
      label: [
        "stale",
        "overdue",
        "hot",
        "open",
        "high_intent",
        "unhappy",
        "stage_suggested",
      ].includes(extra.metric)
        ? label
        : `${label}, ${when}`,
      remove: () =>
        Object.assign(extra, { metric: "", period: "", from: "", to: "" }),
    });
  }
  if (extra.temperature)
    chips.push({
      key: "temperature",
      label: extra.temperature,
      remove: () => (extra.temperature = ""),
    });
  return chips;
});
const CATEGORY_LABELS: Record<string, string> = {
  industry: __("Industry"),
  state: __("State"),
  district: __("District"),
  org_size: __("Organisation size"),
  last_call_result: __("Last call"),
  last_reply_class: __("Replied"),
};
function categoryValueLabel(key: string, value: string) {
  if (key === "last_call_result")
    return OUTCOMES.find((o) => o.value === value)?.label || value;
  if (key === "last_reply_class")
    return REPLY_LOOK[value as ReplyClass]?.label || value;
  return value;
}
// the filters that live in More filters, as chips under the toolbar
const hiddenChips = computed(() => {
  const chips = [...extraChips.value];
  if (filters.segment)
    chips.push({
      key: "segment",
      label: __("Segment: {0}", filters.segment),
      remove: () => (filters.segment = ""),
    });
  if (filters.department)
    chips.push({
      key: "department",
      label: __("Department: {0}", filters.department),
      remove: () => (filters.department = ""),
    });
  for (const [key, label] of Object.entries(CATEGORY_LABELS))
    for (const value of categories.value[key as keyof LeadCategories])
      chips.push({
        key: `${key}:${value}`,
        label: `${label}: ${categoryValueLabel(key, value)}`,
        remove: () =>
          (categories.value = {
            ...categories.value,
            [key]: categories.value[key as keyof LeadCategories].filter(
              (v) => v !== value
            ),
          }),
      });
  return chips;
});
const page = ref(queryPage());

const hasFilters = computed(
  () =>
    !!(
      search.value.trim() ||
      filters.stage ||
      filters.owner ||
      filters.assigned_to ||
      filters.segment ||
      filters.department ||
      filters.created_by ||
      filters.handed_over ||
      filters.called ||
      extra.source ||
      (hasFollowUpDate.value && followUpRange(filters.follow_up_date)[0]) ||
      hasCategories.value ||
      extra.metric ||
      extraChips.value.length
    )
);

const created = computed({
  get: () =>
    extra.metric === "new" && CREATED_PERIODS.includes(extra.period || "month")
      ? extra.period || "month"
      : "",
  set: (value: string) => {
    if (!value) {
      if (created.value)
        Object.assign(extra, { metric: "", period: "", from: "", to: "" });
      return;
    }
    const custom = value === "custom";
    Object.assign(extra, {
      metric: "new",
      period: value,
      from: custom ? extra.from : "",
      to: custom ? extra.to : "",
    });
  },
});
// the calendar button goes by the tab: on Called the leads called that day, elsewhere those
// created or worked on that day (a stage move, call, note, edit…). `activity` marks the picked
// day whatever the tab; dayFilter turns it into what the ERP site is asked
const today = dayjs().format("YYYY-MM-DD");
const pickedDay = computed(() =>
  extra.metric === "activity" &&
  extra.period === "custom" &&
  extra.from === extra.to
    ? extra.from
    : ""
);
const dayFilter = computed(() => {
  const called = view.value === "called";
  if (options.value?.can_filter_activity) return called ? "called" : "activity";
  // an older TBO Smart: Called's own dates (the last call), else the leads created that day
  return called ? null : "new";
});
const dayHint = computed(() => {
  if (view.value === "called") return __("Leads called on that day");
  return dayFilter.value === "activity"
    ? __("Leads created or worked on that day")
    : __("Leads created on that day");
});
const pickedDayLabel = computed(() => {
  const day = pickedDay.value && dayjs(pickedDay.value).format("D MMM YYYY");
  if (view.value === "called")
    return day ? __("Called on {0}", day) : __("Called on…");
  if (dayFilter.value === "activity")
    return day ? __("Active on {0}", day) : __("Active on…");
  return day ? __("Created on {0}", day) : __("Created on…");
});
// a click on the date's text only focuses it: the browser opens its calendar from its own small icon
function openDayPicker(event: MouseEvent) {
  try {
    (event.currentTarget as HTMLInputElement).showPicker();
  } catch {
    // an older browser without showPicker: the date can still be typed
  }
}
function pickDay(day: string) {
  if (!day) {
    if (pickedDay.value)
      Object.assign(extra, { metric: "", period: "", from: "", to: "" });
    return;
  }
  filters.called = "";
  Object.assign(extra, {
    metric: "activity",
    period: "custom",
    from: day,
    to: day,
  });
}
// Last called and a picked day both say when: the later choice stands
watch(
  () => filters.called,
  (value) => {
    if (value) pickDay("");
  }
);
// a custom period waits for both dates before the list asks for it
const waitingForDates = computed(
  () =>
    !!extra.metric &&
    extra.period === "custom" &&
    !(extra.from && extra.to && extra.from <= extra.to)
);

function clearFilters() {
  search.value = "";
  Object.assign(filters, {
    stage: "",
    owner: "",
    assigned_to: "",
    segment: "",
    department: "",
    created_by: "",
    handed_over: "",
    called: "",
    due: "",
    follow_up_date: "",
  });
  categories.value = emptyCategories();
  Object.assign(extra, {
    source: "",
    temperature: "",
    metric: "",
    period: "",
    from: "",
    to: "",
  });
}

function showAll() {
  clearFilters();
  view.value = "all";
}

loadLeadOptions();
const options = computed(() => leadOptions.data as LeadOptions | undefined);
const hasDaily = computed(() => !!options.value?.has_daily_report);
const canViewBusiness = computed(() => !!options.value?.can_view_business);
const hasBatches = computed(() => batchesOn(options.value));
const hasOutreach = computed(() => !!options.value?.outreach);
// a BD (a salesperson who is no manager or head) sees Today's calls, their own leads and
// follow-ups, nothing of the team's: another BD may be calling the same lead (docs/leads.md)
const isBd = computed(() => options.value?.is_bd ?? authStore.isSalesBd);
const seesTeam = computed(() => !isBd.value && !authStore.isDivisionSalesUser);
// a report the company role ticks opens for a BD and a Division Sales User too; the ERP site
// keeps its figures to the leads they may see
const TAB_FEATURES: Partial<Record<LeadTab, string>> = {
  overview: "leads-overview",
  business: "leads-business",
};
function mayOpen(tab: LeadTab) {
  const feature = TAB_FEATURES[tab];
  if (feature && authStore.companyPermissions?.[feature]?.open) return true;
  if (isBd.value && !BD_TABS.includes(tab)) return false;
  return seesTeam.value || !TEAM_TABS.includes(tab);
}
// Today's calls is the Call today list for people who get call batches: one place
const tabs = computed(() =>
  TABS.filter((tab) => {
    if (!mayOpen(tab.value)) return false;
    if (tab.value === "daily") return hasDaily.value;
    if (tab.value === "business") return canViewBusiness.value;
    if (tab.value === "outreach") return hasOutreach.value;
    if (tab.value === "today")
      return hasBatches.value && !authStore.hideTodaysCalls;
    if (tab.value === "call_today") return !hasBatches.value;
    return true;
  })
);
// the lists sit in the pills, with the count of the one open; the reports are links beside them
const REPORTS: LeadTab[] = [
  "overview",
  "daily",
  "outreach",
  "commission",
  "business",
];
const listTabs = computed(() =>
  tabs.value
    .filter((tab) => !REPORTS.includes(tab.value))
    .map((tab) => ({
      ...tab,
      count: tab.value === view.value ? viewTotals[tab.value] ?? null : null,
    }))
);
const reportTabs = computed(() =>
  tabs.value.filter((tab) => REPORTS.includes(tab.value))
);
const isReport = computed(() => REPORTS.includes(view.value));
// "Go to all leads" opens the list a person starts on: Today's calls or All
const listHome = computed<LeadTab>(() =>
  listTabs.value.some((t) => t.value === "all")
    ? "all"
    : listTabs.value[0]?.value ?? "all"
);
// each report names itself in the header; the lists share "Leads"
const HEADINGS: Partial<Record<LeadTab, { title: string; subtitle: string }>> =
  {
    overview: {
      title: __("Team overview"),
      subtitle: __("How the team is doing, and who to call next."),
    },
    daily: {
      title: __("Daily report"),
      subtitle: __("Calls, meetings, proposals and new leads, day by day."),
    },
    commission: {
      title: __("Commission"),
      subtitle: __("What each person earned on the money collected."),
    },
    business: {
      title: __("Business"),
      subtitle: __("Revenue, pipeline and departments at a glance."),
    },
    outreach: {
      title: __("Outreach"),
      subtitle: __("First messages the AI drafted, waiting for a person."),
    },
  };
const heading = computed(
  () =>
    HEADINGS[view.value] ?? {
      title: __("Leads"),
      subtitle: __("Track, call and follow up with every lead in one place."),
    }
);
function pickView(tab: LeadTab) {
  view.value = tab;
  picked.value = true;
}
const homeTab = computed<LeadTab>(defaultTab);
// the tab was picked by hand: the options arriving later don't move it
const picked = ref(false);
// an old link to a tab this person or the ERP site doesn't have
// a picked day in the link was asked before the options said what the ERP site can answer
watch(
  () => options.value?.can_filter_activity,
  () => {
    if (isList.value && pickedDay.value) reloadLeads();
  }
);
watch(options, (value) => {
  if (!value) return;
  if (!picked.value && !queryValue("view") && view.value === "overview")
    view.value = homeTab.value;
  if (!value.has_daily_report && view.value === "daily")
    view.value = "overview";
  if (!hasBatches.value && view.value === "today")
    view.value = isBd.value ? "call_today" : "overview";
  if (hasBatches.value && view.value === "call_today")
    view.value = authStore.hideTodaysCalls ? homeTab.value : "today";
  if (authStore.hideTodaysCalls && view.value === "today")
    view.value = homeTab.value;
  // a link to a tab the person may not open
  if (value && !value.can_view_business && view.value === "business")
    view.value = "overview";
  if (!value.outreach && view.value === "outreach") view.value = "overview";
  // an old link to a tab they don't have
  if (!mayOpen(view.value)) view.value = homeTab.value;
});

const stageOptions = computed(() => [
  { label: __("Any stage"), value: "" },
  ...(options.value?.stages ?? []).map((s) => ({
    label: s.label || s.name,
    value: s.name,
  })),
]);
// only once the ERP site has departments; an older TBO Smart leaves the filter out
const departmentFilter = computed(() => {
  const list = usableDepartments(options.value, filters.department);
  return list.length
    ? [
        { label: __("Any department"), value: "" },
        ...list.map((d) => ({ label: d.name, value: d.name })),
      ]
    : [];
});
const ownerOptions = computed(() => [
  { label: __("Any owner"), value: "" },
  ...salespersonChoices(options.value, filters.owner),
]);
const assigneeOptions = computed(() => [
  { label: __("Assigned to anyone"), value: "" },
  ...salespersonChoices(options.value, filters.assigned_to),
]);

// Follow-up has its own cards (when they are due), so the stage cards stay out there. Declared
// before the list: its makeParams runs as the page sets up, and a const declared later throws
// there ("Cannot access before initialization"), so the list never loads
const hasStageCards = computed(
  () => isList.value && view.value !== "follow_up"
);

/** What narrows the list: its tab, filters and search. The list adds its page, and the
 * export takes these as they are, so it holds the same leads. */
function listFilters() {
  const metric = (pickedDay.value ? dayFilter.value : extra.metric) || null;
  return {
    search: appliedSearch.value.trim() || null,
    stage: filters.stage || null,
    owner: filters.owner || null,
    assigned_to: filters.assigned_to || null,
    segment: filters.segment || null,
    department: filters.department || null,
    ...categories.value,
    source: extra.source || null,
    temperature: extra.temperature || null,
    metric,
    period: metric ? extra.period || "month" : null,
    from_date: extra.metric
      ? extra.from || null
      : view.value === "called"
      ? calledRange(filters.called)[0]
      : null,
    to_date: extra.metric
      ? extra.to || null
      : view.value === "called"
      ? calledRange(filters.called)[1]
      : null,
    // only where its control shows, so it never narrows another tab unseen
    created_by_me:
      (isBd.value || view.value === "mine") && filters.created_by === "me"
        ? 1
        : null,
    handed_over: !isBd.value && filters.handed_over === "yes" ? 1 : null,
    due: view.value === "follow_up" ? filters.due || null : null,
    due_from: hasFollowUpDate.value
      ? followUpRange(filters.follow_up_date)[0]
      : null,
    due_to: hasFollowUpDate.value
      ? followUpRange(filters.follow_up_date)[1]
      : null,
    view: isList.value ? view.value : "all",
  };
}

const leads = createResource({
  url: "helpdesk.api.leads.list_leads",
  makeParams: () => ({
    ...listFilters(),
    stage_counts: hasStageCards.value ? 1 : null,
    start: (page.value - 1) * PAGE_LENGTH,
    page_length: PAGE_LENGTH,
  }),
  auto: isList.value && !waitingForDates.value,
});

// the export reads the whole list on the server, page by page; it takes a while on a big one
const exporting = ref(false);
// the server's limit (helpdesk.lead_export.MAX_ROWS): a bigger list is narrowed first
const EXPORT_MAX = 5000;

async function exportLeads() {
  if (exporting.value) return;
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(listFilters())) {
    if (value === null || value === "" || value === undefined) continue;
    query.set(
      key,
      Array.isArray(value) ? JSON.stringify(value) : String(value)
    );
  }
  exporting.value = true;
  try {
    const response = await fetch(
      `/api/method/helpdesk.api.leads.export_leads?${query}`,
      { headers: { Accept: "application/octet-stream, application/json" } }
    );
    if (!response.ok) throw await exportError(response);
    const name =
      /filename="?([^";]+)"?/.exec(
        response.headers.get("Content-Disposition") || ""
      )?.[1] || "leads.xlsx";
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement("a");
    link.href = url;
    link.download = name;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  } catch (e) {
    // a network failure is a TypeError ("Failed to fetch"): say it in plain words
    toast.error(
      e instanceof TypeError
        ? __("Couldn't export the leads. Check your connection and try again.")
        : errorText(e, __("Couldn't export the leads. Try again."))
    );
  } finally {
    exporting.value = false;
  }
}

/** The server's own message for a refused export (too many leads, the ERP site away). */
async function exportError(response: Response) {
  try {
    const body = await response.json();
    const messages = JSON.parse(body._server_messages || "[]");
    const text = messages.length
      ? JSON.parse(messages[0]).message
      : body.exception;
    return new Error(text || response.statusText);
  } catch {
    return new Error(response.statusText);
  }
}

// new leads taken today and yesterday; quiet on failure (the strip just stays out). The
// Overview brings it with its own request, so only the list asks for it here.
const intake = createResource({
  url: "helpdesk.api.leads.get_lead_intake",
  auto: isList.value && !authStore.isSalesBd && !authStore.isDivisionSalesUser,
  onSuccess(data: LeadIntake) {
    intakeData.value = data;
  },
  onError() {},
});
const intakeData = ref<LeadIntake>();
const overviewSettled = ref(false);
const intakeLoading = computed(
  () => intake.loading || (view.value === "overview" && !overviewSettled.value)
);
const intakeOn = computed(() => !!intakeData.value?.available);

function takeOverviewIntake(value: LeadIntake | undefined) {
  overviewSettled.value = true;
  if (value) intakeData.value = value;
}

// the cached answer shows at once, and is asked again each time the page opens
if (isList.value) staleLeads.fetch();

watch(view, (tab) => {
  if (isList.value && !intakeData.value && seesTeam.value) intake.fetch();
  if (isList.value && !staleLeads.data && !staleLeads.loading)
    staleLeads.fetch();
});

function refresh() {
  if (view.value === "today") todayPanel.value?.reload();
  else if (view.value === "overview") overviewPanel.value?.reload();
  else if (view.value === "daily") dailyPanel.value?.reload();
  else if (view.value === "business") businessPanel.value?.reload();
  else if (view.value === "outreach") outreachPanel.value?.reload();
  else if (view.value === "commission") commissionPanel.value?.reload();
  else {
    intake.submit({ fresh: 1 });
    staleLeads.submit({ fresh: 1 });
    followUpCards.value?.reload();
    for (const key of Object.keys(viewTotals)) delete viewTotals[key];
    if (!waitingForDates.value) reloadLeads();
  }
}

// an older answer must not land over a newer one (a quick tab or filter change)
function reloadLeads() {
  leads.abort();
  leads.reload();
}

const data = computed(
  () =>
    leads.data as
      | {
          rows: LeadRow[];
          total: number;
          /** {stage: leads} without the Stage filter; missing from an older TBO Smart */
          stage_counts?: Record<string, number>;
          /** the ERP site is away: the hub's saved copy, as of `copied_at` */
          from_copy?: boolean;
          copied_at?: string;
        }
      | undefined
);
// an older TBO Smart sends no source with the rows: no column then, rather than all "Not set"
const showSource = computed(
  () => !!data.value?.rows.some((row) => "source" in row)
);
// likewise for who each lead is assigned to
const showAssigned = computed(
  () => !!data.value?.rows.some((row) => "assigned_to" in row)
);
// idle days by lead name; empty while the ERP site's TBO Smart is older than this
const quiet = computed(
  () =>
    new Map(
      ((staleLeads.data?.leads ?? []) as StaleLead[]).map((l) => [
        l.name,
        l.idle_days,
      ])
    )
);
const statuses = computed(
  () => new Map((data.value?.rows ?? []).map((r) => [r.name, clientStatus(r)]))
);
// "All stages" first, then the stages with leads in their pipeline order; the one picked stays
// even at 0, so it can be seen and let go
const stageCards = computed(() => {
  const counts = data.value?.stage_counts;
  if (!hasStageCards.value || !counts) return [];
  const stages = (options.value?.stages ?? [])
    .filter((s) => counts[s.name] || s.name === filters.stage)
    .map((s) => ({
      value: s.name,
      label: s.label || s.name,
      count: counts[s.name] ?? 0,
    }));
  const all = Object.values(counts).reduce((sum, n) => sum + n, 0);
  return [{ value: "", label: __("All stages"), count: all }, ...stages];
});
// under the toolbar: how many leads this tab holds, or match its filters out of them
const countText = computed(() => {
  const total = viewTotals[view.value];
  if (hasFilters.value && total !== undefined)
    return __("of {0} leads match", total.toLocaleString());
  if (hasFilters.value)
    return data.value?.total === 1 ? __("lead matches") : __("leads match");
  return data.value?.total === 1 ? __("lead") : __("leads");
});
const pageCount = computed(() =>
  Math.max(Math.ceil((data.value?.total ?? 0) / PAGE_LENGTH), 1)
);
const rangeText = computed(() => {
  const total = data.value?.total ?? 0;
  const first = (page.value - 1) * PAGE_LENGTH + 1;
  const last = Math.min(page.value * PAGE_LENGTH, total);
  return __("{0}–{1} of {2}", String(first), String(last), String(total));
});

// an old link, or leads removed on the ERP site: go to the last page there is
watch(data, (d) => {
  if (d && page.value > pageCount.value) page.value = pageCount.value;
  if (!d) return;
  // an unfiltered answer is the tab's whole count; a filtered one asks for it once
  if (!hasFilters.value) viewTotals[view.value] = d.total;
  else loadViewTotal();
});
// each list tab's whole count, filters aside: its pill, and "12 of 404 leads match"
const viewTotals = reactive<Record<string, number>>({});
function loadViewTotal() {
  const v = view.value;
  if (!isList.value || v in viewTotals) return;
  call("helpdesk.api.leads.list_leads", { view: v, page_length: 1 })
    .then((r: { total: number }) => (viewTotals[v] = r.total))
    .catch(() => {});
}

// the URL changed from outside (the sidebar, back and forward): take its state,
// page included, without the reset to page 1 below
let fromRoute = false;
watch(
  () => route.query,
  () => {
    if (route.name !== "Leads") return;
    const wanted = {
      view: queryView(),
      q: queryValue("q"),
      stage: queryValue("stage"),
      owner: queryValue("owner"),
      assigned_to: queryValue("assigned_to"),
      segment: queryValue("segment"),
      department: queryValue("department"),
      created_by: queryValue("created_by"),
      handed_over: queryValue("handed_over"),
      called: queryValue("called"),
      due: queryValue("due"),
      follow_up_date: queryValue("follow_up_date"),
      page: queryPage(),
      extra: queryExtra(),
      categories: queryCategories(),
    };
    if (
      JSON.stringify({ ...extra }) === JSON.stringify(wanted.extra) &&
      JSON.stringify(categories.value) === JSON.stringify(wanted.categories) &&
      view.value === wanted.view &&
      appliedSearch.value.trim() === wanted.q.trim() &&
      filters.stage === wanted.stage &&
      filters.owner === wanted.owner &&
      filters.assigned_to === wanted.assigned_to &&
      filters.segment === wanted.segment &&
      filters.department === wanted.department &&
      filters.created_by === wanted.created_by &&
      filters.handed_over === wanted.handed_over &&
      filters.called === wanted.called &&
      (wanted.view !== "follow_up" || filters.due === wanted.due) &&
      filters.follow_up_date === wanted.follow_up_date &&
      page.value === wanted.page
    )
      return;
    fromRoute = true;
    view.value = wanted.view;
    search.value = appliedSearch.value = wanted.q;
    Object.assign(filters, {
      stage: wanted.stage,
      owner: wanted.owner,
      assigned_to: wanted.assigned_to,
      segment: wanted.segment,
      department: wanted.department,
      created_by: wanted.created_by,
      handed_over: wanted.handed_over,
      called: wanted.called,
      due: wanted.due,
      follow_up_date: wanted.follow_up_date,
    });
    Object.assign(extra, wanted.extra);
    categories.value = wanted.categories;
    page.value = wanted.page;
  }
);

// a new view, search or filter starts again at page 1
watch(
  [
    view,
    appliedSearch,
    () => ({ ...filters }),
    () => ({ ...extra }),
    categories,
  ],
  () => {
    if (!fromRoute) page.value = 1;
  }
);

watch(
  [
    view,
    appliedSearch,
    () => ({ ...filters }),
    () => ({ ...extra }),
    page,
    categories,
  ],
  ([v, q, f, x, p, c]) => {
    fromRoute = false;
    router.replace({
      query: {
        ...route.query,
        view: v === homeTab.value ? undefined : v,
        q: q.trim() || undefined,
        stage: f.stage || undefined,
        owner: f.owner || undefined,
        assigned_to: f.assigned_to || undefined,
        segment: f.segment || undefined,
        department: f.department || undefined,
        created_by: f.created_by || undefined,
        handed_over: f.handed_over || undefined,
        called: f.called || undefined,
        due: v === "follow_up" ? f.due || undefined : undefined,
        follow_up_date: hasFollowUpDate.value
          ? f.follow_up_date || undefined
          : undefined,
        industry: c.industry.length ? c.industry : undefined,
        state: c.state.length ? c.state : undefined,
        district: c.district.length ? c.district : undefined,
        org_size: c.org_size.length ? c.org_size : undefined,
        product: c.product.length ? c.product : undefined,
        last_call_result: c.last_call_result.length
          ? c.last_call_result
          : undefined,
        last_reply_class: c.last_reply_class.length
          ? c.last_reply_class
          : undefined,
        source: x.source || undefined,
        temperature: x.temperature || undefined,
        metric: x.metric || undefined,
        // the Overview keeps its own period in the URL too
        period: x.period || undefined,
        from: x.from || undefined,
        to: x.to || undefined,
        page: p > 1 ? String(p) : undefined,
      },
    });
    if (isList.value && !waitingForDates.value) reloadLeads();
  }
);

function createdNotOwned(row: LeadRow) {
  const me = authStore.userId;
  return !!row.created_by && row.created_by === me && row.lead_owner !== me;
}

/** The line under a lead's name, only the parts it has, so a separator never leads it. */
function rowDetails(row: LeadRow) {
  return [
    { key: "company", text: row.company_name, truncate: true },
    { key: "department", text: departmentLabel(row), sr: __("Department") },
    { key: "segment", text: row.segment },
    { key: "category", text: categoryLabel(row), sr: __("Category") },
    {
      key: "contact",
      text: row.mobile_no || row.email_id,
      truncate: true,
      numbers: true,
    },
  ].filter((part) => part.text);
}

// the redesign's table: uppercase headings on the light band, pills for the stage
const TH_ROW =
  "h-11 border-b border-outline-gray-2 bg-surface-gray-1 text-left text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6";
const PILL =
  "inline-flex h-[26px] items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 text-xs font-semibold";
const BULK_BUTTON =
  "inline-flex h-9 items-center gap-2 rounded-[10px] border border-white/30 px-3.5 text-[13px] font-semibold text-ink-base transition-colors hover:bg-white/10 disabled:opacity-50";

/** The next follow-up as the table shows it: a tag for overdue and today, in its tone. */
function followUp(row: LeadRow) {
  if (!row.next_follow_up)
    return { text: "", tag: "", ink: "text-ink-gray-6", tagBg: "" };
  const day = dayjs(row.next_follow_up);
  const today = dayjs().startOf("day");
  if (day.isBefore(today))
    return {
      text: day.format("D MMM"),
      tag: __("OVERDUE"),
      ink: "text-danger",
      tagBg: "bg-danger-soft",
    };
  if (day.isSame(today, "day"))
    return {
      // a follow-up with a time shows it; one set for the day shows only the tag
      text: row.next_follow_up.length > 10 ? day.format("h:mm A") : "",
      tag: __("TODAY"),
      ink: "text-warning",
      tagBg: "bg-warning-soft",
    };
  return {
    text: day.isSame(today.add(1, "day"), "day")
      ? __("Tomorrow")
      : day.format("ddd, D MMM"),
    tag: "",
    ink: "text-ink-gray-8",
    tagBg: "",
  };
}

function ownerOf(row: LeadRow) {
  return (
    row.owner_name || ownerName(options.value, row.lead_owner) || __("No owner")
  );
}

function rowActions(row: LeadRow) {
  const to = router.resolve({ name: "Lead", params: { leadId: row.name } });
  return [
    {
      label: __("Open lead"),
      icon: LucideSquareArrowOutUpRight,
      onClick: () => router.push(to),
    },
    {
      label: __("Open in a new tab"),
      icon: LucideExternalLink,
      onClick: () => window.open(to.href, "_blank", "noopener"),
    },
    ...(canAssign.value
      ? [
          {
            label: __("Assign to"),
            icon: LucideUserPlus,
            onClick: () => assign([row.name]),
          },
        ]
      : []),
  ];
}

// The name link stays the keyboard and new-tab path; this lets a click anywhere
// else on the row open the lead, without hijacking the row's own controls or a
// text selection.
function onRowClick(event: MouseEvent, row: LeadRow) {
  const target = event.target as HTMLElement;
  if (target.closest("a, button, input, label, [role='button'], [role='menu']"))
    return;
  if (window.getSelection()?.toString()) return;
  router.push({ name: "Lead", params: { leadId: row.name } });
}

function openLead(name: string) {
  if (name) router.push({ name: "Lead", params: { leadId: name } });
  else leads.reload();
}
</script>
