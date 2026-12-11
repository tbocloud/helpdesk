<template>
  <div class="flex h-full flex-col">
    <LayoutHeader>
      <template #left-header>
        <div class="flex min-w-0 flex-col gap-1">
          <div
            class="flex min-w-0 items-center gap-1.5 text-lg font-bold md:text-[28px] md:leading-[1.2] md:tracking-[-0.02em]"
          >
            <router-link
              :to="{ name: 'ContentCalendar' }"
              class="truncate rounded text-ink-gray-6 hover:text-ink-gray-9"
              >{{ __("Content Calendar") }}</router-link
            >
            <LucideChevronRight
              class="size-5 shrink-0 text-ink-gray-5"
              aria-hidden="true"
            />
            <h1 class="truncate text-ink-gray-9">{{ __("Client report") }}</h1>
          </div>
          <p class="hidden text-[14px] text-ink-gray-6 md:block">
            {{
              __(
                "How the client's Instagram and Facebook did and what the content calendar delivered."
              )
            }}
          </p>
        </div>
      </template>
      <template #right-header>
        <Button
          v-if="syncable.length"
          size="md"
          :label="__('Sync now')"
          :tooltip="__('Read the last 90 days from Meta again')"
          :loading="syncing"
          @click="state.syncNow"
        >
          <template #prefix
            ><LucideRefreshCw class="size-[18px]" aria-hidden="true"
          /></template>
        </Button>
        <Button
          size="md"
          :label="__('Download PDF')"
          :tooltip="__('Download this report as a PDF to send to the client')"
          :disabled="!data?.report"
          @click="state.downloadPdf"
        >
          <template #prefix
            ><LucideFileText class="size-[18px]" aria-hidden="true"
          /></template>
        </Button>
      </template>
    </LayoutHeader>

    <div class="relative flex-1 overflow-auto">
      <div class="flex w-full flex-col gap-4 px-4 pb-8 pt-4 md:px-8">
        <SocialReportFilters :state="state" />

        <div
          v-if="report.error"
          class="flex items-center justify-between gap-3 rounded-xl bg-danger-soft px-4 py-3.5 text-[13px] text-danger"
          role="alert"
        >
          {{ errorText(report.error, __("Couldn't load the report.")) }}
          <Button size="sm" :label="__('Retry')" @click="report.reload()" />
        </div>

        <div
          v-else-if="report.loading && !data"
          class="grid grid-cols-2 gap-3 lg:grid-cols-4"
          aria-busy="true"
        >
          <div
            v-for="i in 4"
            :key="i"
            class="h-36 animate-pulse rounded-xl bg-surface-gray-3"
          />
          <div
            v-for="i in 2"
            :key="`chart-${i}`"
            class="col-span-2 h-72 animate-pulse rounded-xl bg-surface-gray-3"
          />
        </div>

        <template v-else-if="data">
          <p
            v-if="!data.clients.length"
            class="rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-14 text-center text-p-sm text-ink-gray-6"
          >
            {{
              __(
                "No clients to report on yet. A client shows here once it has a post in the content calendar or a connected Meta account."
              )
            }}
          </p>

          <div
            v-else-if="data.report"
            class="flex flex-col gap-4 transition-opacity"
            :class="report.loading ? 'opacity-60' : ''"
          >
            <MetaAccountNotices
              :accounts="accounts"
              :has-social="!!social"
              :insights-enabled="data.insights_enabled"
              :no-social-text="
                __(
                  'No social media account is connected for this client, so only the content calendar is reported. Connect Meta from the client\'s project, on its Meta tab.'
                )
              "
            />

            <section
              v-if="data.report.highlights.length"
              class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
              :aria-labelledby="ids.highlights"
            >
              <h2
                :id="ids.highlights"
                class="text-base font-semibold text-ink-gray-9"
              >
                {{ __("Highlights") }}
              </h2>
              <ul class="flex flex-col gap-2">
                <li
                  v-for="(line, i) in data.report.highlights"
                  :key="i"
                  class="flex items-start gap-2 text-p-sm text-ink-gray-8"
                >
                  <component
                    :is="TONES[line.tone].icon"
                    class="mt-0.5 size-4 shrink-0"
                    :class="TONES[line.tone].ink"
                    aria-hidden="true"
                  />
                  <span>
                    <span class="sr-only">{{ TONES[line.tone].label }}: </span>
                    {{ line.text }}
                  </span>
                </li>
              </ul>
            </section>

            <template v-if="social">
              <!-- the period, and what it comes to in one sentence -->
              <section
                class="flex flex-col gap-1 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
                :aria-labelledby="ids.summary"
              >
                <h2
                  :id="ids.summary"
                  class="text-base font-semibold text-ink-gray-9"
                >
                  {{ __("Instagram and Facebook insights") }}
                </h2>
                <p class="text-sm text-ink-gray-6">
                  {{ state.periodLabel }}
                  <template v-if="social.days.length">
                    ·
                    {{
                      __(
                        "compared with the previous {0} days",
                        String(social.days.length)
                      )
                    }}
                  </template>
                </p>
                <p class="mt-1 text-p-sm text-ink-gray-8">{{ summaryText }}</p>
              </section>

              <!-- the four numbers, both platforms added up and split underneath -->
              <div
                class="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5"
              >
                <section
                  v-for="kpi in kpis"
                  :key="kpi.label"
                  class="flex flex-col gap-2 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
                >
                  <h3
                    class="text-[11px] font-bold uppercase tracking-[0.06em] text-ink-gray-7"
                  >
                    {{ kpi.label }}
                  </h3>
                  <p
                    class="text-3xl font-bold tabular-nums tracking-[-0.02em] text-ink-gray-9"
                  >
                    {{ kpi.value }}
                  </p>
                  <p v-if="kpi.sub" class="text-xs text-ink-gray-6">
                    {{ kpi.sub }}
                  </p>
                  <div
                    v-if="kpi.split.length > 1 && kpi.splitTotal"
                    class="flex h-1.5 overflow-hidden rounded-full bg-surface-gray-2"
                    aria-hidden="true"
                  >
                    <span
                      v-for="part in kpi.split"
                      :key="part.platform"
                      :style="{
                        width: `${percent(part.share, kpi.splitTotal)}%`,
                        background: cssColor(PLATFORM_COLORS[part.platform]),
                      }"
                    />
                  </div>
                  <ul class="mt-auto flex flex-col gap-1">
                    <li
                      v-for="part in kpi.split"
                      :key="part.platform"
                      class="flex items-center gap-1.5 text-xs text-ink-gray-7"
                    >
                      <ChannelIcon
                        :channel="part.platform"
                        class="size-3.5 shrink-0"
                      />
                      <span class="min-w-0 flex-1 truncate">
                        {{ __(part.platform) }}
                        <span class="font-mono tabular-nums text-ink-gray-9">{{
                          part.value
                        }}</span>
                      </span>
                      <span
                        v-if="part.change"
                        class="inline-flex items-center gap-0.5 rounded px-1 py-px font-mono text-[11px] tabular-nums"
                        :class="CHANGE_CLASSES[part.change.direction]"
                      >
                        <component
                          :is="CHANGE_ICONS[part.change.direction]"
                          class="size-3"
                          aria-hidden="true"
                        />
                        {{ part.change.text }}
                      </span>
                    </li>
                  </ul>
                </section>
              </div>

              <div class="grid grid-cols-1 gap-4 lg:grid-cols-2">
                <ChartCard
                  :title="__('Daily reach by platform')"
                  :hint="__('People who saw the content each day')"
                >
                  <WeekLineChart
                    v-if="hasAny(dailyReach)"
                    :days="social.days"
                    :series="dailyReach"
                    :label="__('Daily reach by platform')"
                    :day-format="dayFormat"
                  />
                  <EmptyChart v-else :text="__('No reach in this period.')" />
                </ChartCard>

                <ChartCard
                  :title="__('Engagement rate by day')"
                  :hint="
                    __(
                      'Engagements per person reached that day, in percent; days that reached fewer than {0} people are left out',
                      String(MIN_RATE_REACH)
                    )
                  "
                >
                  <WeekLineChart
                    v-if="hasAny(dailyRate)"
                    :days="social.days"
                    :series="dailyRate"
                    :label="__('Engagement rate by day, in percent')"
                    :day-format="dayFormat"
                  />
                  <EmptyChart v-else :text="__('No reach in this period.')" />
                </ChartCard>

                <ChartCard
                  :title="__('Follower growth')"
                  :hint="
                    __('Follows minus unfollows, added up from the first day')
                  "
                  :note="growth.length ? followsNote : ''"
                >
                  <WeekLineChart
                    v-if="growth.length"
                    :days="social.days"
                    :series="growth"
                    :label="__('Follower growth')"
                    :day-format="dayFormat"
                  />
                  <EmptyChart v-else :text="followsNote" />
                </ChartCard>

                <ChartCard
                  :title="__('New followers per week')"
                  :hint="__('Follows each week, Monday to Sunday')"
                  :note="weekly.series.length ? followsNote : ''"
                >
                  <BarChart
                    v-if="weekly.series.length"
                    :categories="weekly.categories"
                    :series="weekly.series"
                    :label="__('New followers per week')"
                  />
                  <EmptyChart v-else :text="followsNote" />
                </ChartCard>

                <ChartCard
                  :title="__('Engagement rate by post format')"
                  :hint="
                    __(
                      'Interactions per person reached, over the period\'s posts of each format'
                    )
                  "
                >
                  <BarChart
                    v-if="formats.categories.length"
                    :categories="formats.categories"
                    :series="formats.series"
                    :label="__('Engagement rate by post format, in percent')"
                    unit="%"
                    horizontal
                    :height="formats.height"
                  />
                  <EmptyChart v-else :text="__('No posts reached anyone.')" />
                </ChartCard>

                <ChartCard
                  :title="__('What people did')"
                  :hint="__('Each kind of interaction on the period\'s posts')"
                  :note="
                    __(
                      'The share of each platform\'s interactions. Facebook\'s likes are its reactions; only Instagram counts saves.'
                    )
                  "
                >
                  <table class="w-full text-sm">
                    <thead>
                      <tr class="text-left text-xs text-ink-gray-6">
                        <th scope="col" class="pb-2 font-medium">
                          {{ __("Interaction") }}
                        </th>
                        <th
                          v-for="p in platforms"
                          :key="p.platform"
                          scope="col"
                          class="pb-2 font-medium"
                        >
                          <span class="inline-flex items-center gap-1.5">
                            <ChannelIcon
                              :channel="p.platform"
                              class="size-3.5"
                            />
                            {{ __(p.platform) }}
                          </span>
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr
                        v-for="action in interactions"
                        :key="action.label"
                        class="border-t border-outline-gray-1"
                      >
                        <th
                          scope="row"
                          class="py-2 pr-3 text-left font-normal text-ink-gray-8"
                        >
                          {{ action.label }}
                        </th>
                        <td
                          v-for="cell in action.cells"
                          :key="cell.platform"
                          class="py-2 pr-3 align-middle"
                        >
                          <span
                            v-if="cell.na"
                            class="text-xs text-ink-gray-5"
                            :title="cell.na"
                            >{{ __("N/A") }}</span
                          >
                          <div v-else class="flex flex-col gap-1">
                            <span
                              class="font-mono text-xs tabular-nums text-ink-gray-9"
                            >
                              {{ formatCount(cell.count) }}
                              <span class="text-ink-gray-6"
                                >· {{ cell.share }}%</span
                              >
                            </span>
                            <span
                              class="h-1 rounded-full bg-surface-gray-2"
                              aria-hidden="true"
                            >
                              <span
                                class="block h-full rounded-full"
                                :style="{
                                  width: `${cell.share}%`,
                                  background: cssColor(
                                    PLATFORM_COLORS[cell.platform]
                                  ),
                                }"
                              />
                            </span>
                          </div>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </ChartCard>

                <ChartCard
                  :title="__('Profile actions')"
                  :hint="__('What people did on the profile, not on a post')"
                >
                  <table class="w-full text-sm">
                    <thead>
                      <tr class="text-left text-xs text-ink-gray-6">
                        <th scope="col" class="pb-2 font-medium">
                          {{ __("Action") }}
                        </th>
                        <th
                          v-for="p in platforms"
                          :key="p.platform"
                          scope="col"
                          class="pb-2 text-right font-medium"
                        >
                          <span class="inline-flex items-center gap-1.5">
                            <ChannelIcon
                              :channel="p.platform"
                              class="size-3.5"
                            />
                            {{ __(p.platform) }}
                          </span>
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr
                        v-for="action in PROFILE_ACTIONS"
                        :key="action.field"
                        class="border-t border-outline-gray-1"
                      >
                        <th
                          scope="row"
                          class="py-2.5 pr-3 text-left font-normal text-ink-gray-8"
                        >
                          <span class="inline-flex items-center gap-2">
                            <component
                              :is="action.icon"
                              class="size-4 text-ink-gray-6"
                              aria-hidden="true"
                            />
                            {{ action.label }}
                          </span>
                        </th>
                        <td
                          v-for="p in platforms"
                          :key="p.platform"
                          class="py-2.5 text-right font-mono tabular-nums"
                        >
                          <span
                            v-if="p.unavailable[action.field]"
                            class="text-ink-gray-5"
                            :title="p.unavailable[action.field]"
                            >{{ __("N/A") }}</span
                          >
                          <span v-else class="text-ink-gray-9">{{
                            formatCount(p.current[action.field])
                          }}</span>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                  <ul
                    v-if="profileNotes.length"
                    class="flex flex-col gap-1 text-xs text-ink-gray-6"
                  >
                    <li v-for="note in profileNotes" :key="note">
                      {{ note }}
                    </li>
                  </ul>
                </ChartCard>

                <ChartCard
                  :title="__('Best time to post')"
                  :hint="bestTimeHint"
                >
                  <div v-if="bestTime.best" class="flex flex-col gap-2">
                    <div class="overflow-x-auto">
                      <table
                        class="w-full border-separate border-spacing-0.5"
                        :aria-label="__('Engagement rate by weekday and time')"
                      >
                        <thead>
                          <tr>
                            <td />
                            <th
                              v-for="slot in bestTime.slots"
                              :key="slot"
                              scope="col"
                              class="pb-1 text-center text-2xs font-medium text-ink-gray-6"
                            >
                              {{ slotLabel(slot) }}
                            </th>
                          </tr>
                        </thead>
                        <tbody>
                          <tr
                            v-for="(row, weekday) in bestTime.grid"
                            :key="weekday"
                          >
                            <th
                              scope="row"
                              class="pr-2 text-left text-xs font-medium text-ink-gray-7"
                            >
                              {{ WEEKDAYS[weekday] }}
                            </th>
                            <td
                              v-for="(cell, slot) in row"
                              :key="slot"
                              class="h-7 min-w-[2.25rem] rounded text-center font-mono text-2xs tabular-nums"
                              :class="
                                cell
                                  ? HEAT_LEVELS[cell.level].ink
                                  : 'bg-surface-gray-1 text-ink-gray-4'
                              "
                              :style="
                                cell
                                  ? { background: HEAT_LEVELS[cell.level].fill }
                                  : undefined
                              "
                              :title="
                                cell
                                  ? __(
                                      '{0} posts, {1}% engagement rate',
                                      String(cell.posts),
                                      String(cell.rate)
                                    )
                                  : __('No posts')
                              "
                            >
                              {{ cell ? `${cell.rate}%` : "·" }}
                            </td>
                          </tr>
                        </tbody>
                      </table>
                    </div>
                    <p class="text-xs text-ink-gray-7">
                      {{
                        __(
                          "Best so far: {0} {1}, {2}% over {3} posts. A slot with few posts is a hint, not a rule.",
                          WEEKDAYS[bestTime.best.weekday],
                          slotLabel(bestTime.best.slot, true),
                          String(bestTime.best.rate),
                          String(bestTime.best.posts)
                        )
                      }}
                    </p>
                  </div>
                  <EmptyChart
                    v-else
                    :text="__('No posts reached anyone in the last 90 days.')"
                  />
                </ChartCard>
              </div>

              <!-- who follows: Instagram only, Meta no longer gives Facebook's -->
              <div class="grid grid-cols-1 gap-4 lg:grid-cols-3">
                <ChartCard
                  v-for="donut in audienceDonuts"
                  :key="donut.title"
                  :title="donut.title"
                  :hint="__('Instagram followers')"
                  :note="audienceNote"
                >
                  <div
                    v-if="donut.parts.length"
                    class="flex flex-wrap items-center gap-4"
                  >
                    <DonutChart
                      :parts="donut.parts"
                      :value="donut.value"
                      :caption="donut.caption"
                      :label="donut.title"
                      small
                    />
                    <ul class="flex min-w-0 flex-1 flex-col gap-1">
                      <li
                        v-for="part in donut.parts"
                        :key="part.label"
                        class="flex items-center gap-2 text-xs text-ink-gray-7"
                      >
                        <span
                          class="size-2.5 shrink-0 rounded-sm"
                          :style="{ background: cssColor(part.color) }"
                          aria-hidden="true"
                        />
                        <span class="min-w-0 flex-1 truncate">{{
                          part.label
                        }}</span>
                        <span class="font-mono tabular-nums text-ink-gray-9"
                          >{{ percent(part.value, donut.total) }}%</span
                        >
                      </li>
                    </ul>
                  </div>
                  <EmptyChart v-else :text="audienceMissing" />
                </ChartCard>

                <ChartCard
                  :title="__('Top cities')"
                  :hint="__('Instagram followers')"
                  :note="audienceNote"
                >
                  <ol v-if="cities.length" class="flex flex-col gap-2">
                    <li
                      v-for="city in cities"
                      :key="city.label"
                      class="flex flex-col gap-1"
                    >
                      <span
                        class="flex items-center justify-between gap-2 text-xs"
                      >
                        <span class="min-w-0 truncate text-ink-gray-8">{{
                          city.label
                        }}</span>
                        <span class="font-mono tabular-nums text-ink-gray-9"
                          >{{ formatCount(city.value) }} ·
                          {{ city.share }}%</span
                        >
                      </span>
                      <span
                        class="h-1 rounded-full bg-surface-gray-2"
                        aria-hidden="true"
                      >
                        <span
                          class="block h-full rounded-full bg-brand"
                          :style="{ width: `${city.bar}%` }"
                        />
                      </span>
                    </li>
                  </ol>
                  <EmptyChart v-else :text="audienceMissing" />
                </ChartCard>
              </div>

              <section
                class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
                :aria-labelledby="ids.posts"
              >
                <div class="flex flex-col gap-0.5">
                  <h2
                    :id="ids.posts"
                    class="text-base font-semibold text-ink-gray-9"
                  >
                    {{ __("Top posts") }}
                  </h2>
                  <p class="text-xs text-ink-gray-6">
                    {{ __("The period's posts, most engagements first") }}
                  </p>
                </div>
                <div v-if="social.by_engagement.length" class="overflow-x-auto">
                  <table class="w-full min-w-[720px] text-sm">
                    <thead>
                      <tr class="text-left text-xs text-ink-gray-6">
                        <th scope="col" class="w-8 pb-2 font-medium">#</th>
                        <th scope="col" class="pb-2 font-medium">
                          {{ __("Post") }}
                        </th>
                        <th scope="col" class="pb-2 font-medium">
                          {{ __("Platform") }}
                        </th>
                        <th scope="col" class="pb-2 font-medium">
                          {{ __("Format") }}
                        </th>
                        <th scope="col" class="pb-2 font-medium">
                          {{ __("Posted") }}
                        </th>
                        <th scope="col" class="pb-2 text-right font-medium">
                          {{ __("Reach") }}
                        </th>
                        <th scope="col" class="pb-2 text-right font-medium">
                          {{ __("Engagements") }}
                        </th>
                        <th scope="col" class="pb-2 text-right font-medium">
                          {{ __("Eng. rate") }}
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr
                        v-for="(post, i) in social.by_engagement"
                        :key="post.name"
                        class="border-t border-outline-gray-1"
                      >
                        <td
                          class="py-2 font-mono text-xs tabular-nums text-ink-gray-6"
                        >
                          {{ i + 1 }}
                        </td>
                        <td class="max-w-[320px] py-2 pr-3">
                          <div class="flex items-center gap-2.5">
                            <img
                              v-if="post.thumbnail_url"
                              :src="post.thumbnail_url"
                              alt=""
                              class="size-9 shrink-0 rounded-md object-cover"
                              loading="lazy"
                            />
                            <span
                              v-else
                              class="grid size-9 shrink-0 place-items-center rounded-md bg-surface-gray-2"
                              aria-hidden="true"
                            >
                              <LucideImage class="size-4 text-ink-gray-5" />
                            </span>
                            <a
                              v-if="post.permalink"
                              :href="post.permalink"
                              target="_blank"
                              rel="noopener"
                              class="line-clamp-2 rounded text-ink-gray-8 hover:text-brand-ink hover:underline"
                              >{{ postTitle(post) }}</a
                            >
                            <span v-else class="line-clamp-2 text-ink-gray-8">{{
                              postTitle(post)
                            }}</span>
                          </div>
                        </td>
                        <td class="py-2 pr-3">
                          <span
                            class="inline-flex items-center gap-1.5 text-ink-gray-8"
                          >
                            <ChannelIcon
                              :channel="post.platform"
                              class="size-3.5"
                            />
                            {{ __(post.platform) }}
                          </span>
                        </td>
                        <td class="py-2 pr-3 text-ink-gray-7">
                          {{ post.kind ? __(post.kind) : "—" }}
                        </td>
                        <td class="whitespace-nowrap py-2 pr-3 text-ink-gray-7">
                          {{ dayjs(post.posted_on).format("D MMM, HH:mm") }}
                        </td>
                        <td
                          class="py-2 text-right font-mono tabular-nums text-ink-gray-9"
                        >
                          {{ formatCount(post.reach) }}
                        </td>
                        <td
                          class="py-2 text-right font-mono tabular-nums text-ink-gray-9"
                        >
                          {{ formatCount(post.interactions) }}
                        </td>
                        <td
                          class="py-2 text-right font-mono tabular-nums text-ink-gray-9"
                        >
                          {{
                            post.reach
                              ? `${rate(post.interactions, post.reach)}%`
                              : "—"
                          }}
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
                <p v-else class="py-8 text-center text-p-sm text-ink-gray-6">
                  {{ __("No posts in this period.") }}
                </p>
              </section>
            </template>

            <section
              class="flex flex-col gap-4 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
              :aria-labelledby="ids.calendar"
            >
              <div class="flex flex-col gap-0.5">
                <h2
                  :id="ids.calendar"
                  class="text-base font-semibold text-ink-gray-9"
                >
                  {{ __("Content calendar") }}
                </h2>
                <p class="text-xs text-ink-gray-6">
                  {{
                    __(
                      "The client's posts due in this period, where they are in approval, and their open tasks."
                    )
                  }}
                </p>
              </div>
              <p
                v-if="!calendar.summary.posts"
                class="py-6 text-center text-p-sm text-ink-gray-6"
              >
                {{ __("No posts were due in this period.") }}
              </p>
              <div v-else class="grid grid-cols-1 gap-6 lg:grid-cols-2">
                <dl class="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <div
                    v-for="item in deliveryCounts"
                    :key="item.label"
                    class="flex flex-col gap-0.5 rounded-lg bg-surface-gray-1 px-3 py-2"
                  >
                    <dt class="text-xs text-ink-gray-6">{{ item.label }}</dt>
                    <dd
                      class="font-mono text-lg font-semibold tabular-nums"
                      :class="
                        item.attention ? 'text-danger' : 'text-ink-gray-9'
                      "
                    >
                      {{ item.value }}
                    </dd>
                  </div>
                </dl>
                <ul class="flex flex-col gap-2.5" :aria-label="__('Approval')">
                  <li
                    v-for="stage in approvalStages"
                    :key="stage.key"
                    class="flex flex-col gap-1"
                  >
                    <div
                      class="flex items-baseline justify-between gap-2 text-sm"
                    >
                      <span class="text-ink-gray-8">{{ stage.label }}</span>
                      <b class="font-semibold tabular-nums text-ink-gray-9">{{
                        stage.value
                      }}</b>
                    </div>
                    <span
                      class="h-1.5 overflow-hidden rounded-full bg-surface-gray-2"
                      aria-hidden="true"
                    >
                      <span
                        class="block h-full rounded-full bg-brand"
                        :style="{
                          width: `${percent(
                            stage.value,
                            calendar.summary.posts
                          )}%`,
                        }"
                      />
                    </span>
                  </li>
                </ul>
              </div>
            </section>

            <details
              v-if="social"
              class="group rounded-xl border border-outline-gray-2 bg-surface-base p-4"
            >
              <summary
                class="flex cursor-pointer list-none items-center gap-2 rounded text-base font-semibold text-ink-gray-9 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
              >
                <LucideChevronRight
                  class="size-4 text-ink-gray-6 transition-transform group-open:rotate-90"
                  aria-hidden="true"
                />
                {{ __("Metric definitions and notes") }}
              </summary>
              <dl
                class="mt-3 grid grid-cols-1 gap-x-6 gap-y-3 text-p-sm md:grid-cols-2"
              >
                <div v-for="item in DEFINITIONS" :key="item.term">
                  <dt class="font-medium text-ink-gray-9">{{ item.term }}</dt>
                  <dd class="text-ink-gray-7">{{ item.text }}</dd>
                </div>
              </dl>
            </details>
          </div>
        </template>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import DonutChart, {
  type DonutPart,
} from "@/pages/sales-dashboard/DonutChart.vue";
import WeekLineChart, {
  type WeekLine,
} from "@/pages/sales-dashboard/WeekLineChart.vue";
import { cssColor, percent } from "@/pages/sales-dashboard/salesDashboard";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, dayjs } from "frappe-ui";
import {
  computed,
  defineComponent,
  h,
  toRefs,
  useId,
  type Component,
} from "vue";
import LucideChevronRight from "~icons/lucide/chevron-right";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideFileText from "~icons/lucide/file-text";
import LucideImage from "~icons/lucide/image";
import LucideInfo from "~icons/lucide/info";
import LucideLink from "~icons/lucide/link";
import LucideMessageCircle from "~icons/lucide/message-circle";
import LucideMinus from "~icons/lucide/minus";
import LucideRefreshCw from "~icons/lucide/refresh-cw";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";
import LucideTrendingDown from "~icons/lucide/trending-down";
import LucideTrendingUp from "~icons/lucide/trending-up";
import LucideUserRound from "~icons/lucide/user-round";
import { formatCount } from "./boost";
import BarChart, { type BarSeries } from "./components/BarChart.vue";
import ChannelIcon from "./components/ChannelIcon.vue";
import MetaAccountNotices from "./components/MetaAccountNotices.vue";
import SocialReportFilters from "./components/SocialReportFilters.vue";
import {
  mondayOf,
  type Platform,
  type PlatformSummary,
  type Post,
  type Tone,
  type Totals,
} from "./socialReport";
import { useSocialReport } from "./useSocialReport";

// each platform keeps its own colour on every chart, and a legend or icon names it
const PLATFORM_COLORS: Record<Platform, string> = {
  Instagram: "--channel-instagram",
  Facebook: "--channel-facebook",
};
type Direction = "up" | "down" | "flat";
// a change is said with an arrow and a sign too, never by its colour alone
const CHANGE_CLASSES: Record<Direction, string> = {
  up: "bg-success-soft text-success",
  down: "bg-danger-soft text-danger",
  flat: "bg-surface-gray-2 text-ink-gray-7",
};
const CHANGE_ICONS = {
  up: LucideTrendingUp,
  down: LucideTrendingDown,
  flat: LucideMinus,
};
// a highlight's tone is said in words too, for readers who can't see the icon
const TONES: Record<Tone, { icon: Component; ink: string; label: string }> = {
  good: {
    icon: LucideCircleCheck,
    ink: "text-success",
    label: __("Going well"),
  },
  attention: {
    icon: LucideTriangleAlert,
    ink: "text-warning",
    label: __("Needs attention"),
  },
  info: { icon: LucideInfo, ink: "text-info", label: __("Note") },
};
const WEEKDAYS = [
  __("Mon"),
  __("Tue"),
  __("Wed"),
  __("Thu"),
  __("Fri"),
  __("Sat"),
  __("Sun"),
];
// four steps of the brand colour; every cell also shows its number
const HEAT_LEVELS = [
  {
    fill: "color-mix(in srgb, var(--brand) 12%, transparent)",
    ink: "text-ink-gray-8",
  },
  {
    fill: "color-mix(in srgb, var(--brand) 30%, transparent)",
    ink: "text-ink-gray-9",
  },
  {
    fill: "color-mix(in srgb, var(--brand) 65%, transparent)",
    ink: "text-brand-on",
  },
  { fill: "var(--brand)", ink: "text-brand-on" },
];
// age bands in the order Meta gives them, coloured from the card palette
const AGE_COLORS = [
  "--cc-blue",
  "--cc-violet",
  "--cc-cyan",
  "--cc-green",
  "--cc-amber",
  "--cc-orange",
  "--cc-pink",
];
const GENDERS: Record<string, { label: string; color: string }> = {
  F: { label: __("Women"), color: "--cc-pink" },
  M: { label: __("Men"), color: "--cc-blue" },
  U: { label: __("Not given"), color: "--ink-gray-4" },
};
const TOP_CITIES = 6;
// the fewest people a day must reach for its engagement rate to be drawn
const MIN_RATE_REACH = 20;
const PROFILE_ACTIONS = [
  {
    field: "profile_visits" as const,
    label: __("Profile visits"),
    icon: LucideUserRound,
  },
  {
    field: "link_clicks" as const,
    label: __("Website clicks"),
    icon: LucideLink,
  },
  {
    field: "messages" as const,
    label: __("Messages"),
    icon: LucideMessageCircle,
  },
];
const DEFINITIONS = [
  {
    term: __("Followers"),
    text: __(
      "The accounts' followers on the last day Meta gave. New followers are follows minus unfollows in the period; Instagram counts them only from 100 followers."
    ),
  },
  {
    term: __("Reach"),
    text: __(
      "People who saw the account's content, counted each day on each platform; the same person on both platforms counts twice."
    ),
  },
  {
    term: __("Views"),
    text: __(
      "Times the account's content was played or shown, counted each day on each platform; one person can view it many times. Views replace impressions, which Meta retired."
    ),
  },
  {
    term: __("Engagements"),
    text: __(
      "Likes (Facebook's reactions), comments, shares and saves on the whole account, each day."
    ),
  },
  {
    term: __("Engagement rate"),
    text: __(
      "The period's posts' interactions per person they reached, in percent. By day, it is the day's engagements per person reached that day, for days that reached at least {0} people: on a day that reached almost nobody, a few interactions on older posts would read as hundreds of percent.",
      String(MIN_RATE_REACH)
    ),
  },
  {
    term: __("Profile actions"),
    text: __(
      "Profile visits and website clicks as each platform counts them. Messages are the messages people sent, once the client allowed Meta to share them."
    ),
  },
  {
    term: __("Best time to post"),
    text: __(
      "The last 90 days' posts by the weekday and three hours they went out, in this site's time zone. Empty cells had no posts."
    ),
  },
  {
    term: __("Audience"),
    text: __(
      "Instagram followers this month, for accounts with 100 followers or more; Meta gives the top 45 cities only. Meta no longer gives Facebook's audience."
    ),
  },
  {
    term: __("Change"),
    text: __(
      "Against the same number of days just before. A platform with no numbers then shows no change."
    ),
  },
  {
    term: __("Updates"),
    text: __(
      "Social numbers come from Meta, synced every night; Meta can be up to two days late."
    ),
  },
];

const ids = {
  highlights: useId(),
  summary: useId(),
  posts: useId(),
  calendar: useId(),
};

// a card with a heading, a line on what it shows, and a note on what's missing
const ChartCard = defineComponent({
  props: { title: String, hint: String, note: String },
  setup(props, { slots }) {
    const id = useId();
    return () =>
      h(
        "section",
        {
          class:
            "flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4",
          "aria-labelledby": id,
        },
        [
          h("div", { class: "flex flex-col gap-0.5" }, [
            h(
              "h2",
              { id, class: "text-base font-semibold text-ink-gray-9" },
              props.title
            ),
            props.hint &&
              h("p", { class: "text-xs text-ink-gray-6" }, props.hint),
          ]),
          slots.default?.(),
          props.note &&
            h("p", { class: "text-xs text-ink-gray-6" }, props.note),
        ]
      );
  },
});
const EmptyChart = defineComponent({
  props: { text: String },
  setup: (props) => () =>
    h(
      "p",
      {
        class:
          "grid h-56 place-items-center rounded-lg bg-surface-gray-1 px-6 text-center text-p-sm text-ink-gray-6",
      },
      props.text
    ),
});

// -- the client, the period and the report

const state = useSocialReport(
  ["last_28_days", "this_week", "last_week", "this_month", "last_month"],
  "this_month"
);
const { report, data, social, accounts, syncable, syncing } = toRefs(state);
const calendar = computed(() => data.value!.report!.calendar);

const platforms = computed(() => social.value?.platforms ?? []);
const days = computed(() => social.value?.days ?? []);
const dayFormat = computed(() => (days.value.length > 14 ? "D MMM" : "ddd"));

function series(platform: Platform) {
  return social.value!.series[platform];
}
function sum(values: number[]) {
  return values.reduce((n, v) => n + v, 0);
}
function hasAny(lines: WeekLine[]) {
  return lines.some((line) => line.values.some((v) => (v ?? 0) > 0));
}
/** a share in percent with one decimal; 0 when there is nothing to divide */
function rate(part: number, whole: number) {
  return whole ? Math.round((part / whole) * 1000) / 10 : 0;
}
function signed(n: number) {
  return `${n > 0 ? "+" : ""}${formatCount(n)}`;
}
function direction(n: number): Direction {
  return n > 0 ? "up" : n < 0 ? "down" : "flat";
}

// -- the four numbers

// only against a period with numbers: a platform connected since would read as growth
function change(p: PlatformSummary, field: keyof Totals) {
  const before = p.previous?.[field];
  if (!before) return null;
  const pct = Math.round(((p.current[field] - before) / before) * 100);
  return { direction: direction(pct), text: `${pct > 0 ? "+" : ""}${pct}%` };
}
function totalChange(field: keyof Totals) {
  const compared = platforms.value.filter((p) => p.previous);
  const before = sum(compared.map((p) => p.previous?.[field] ?? 0));
  if (!before) return null;
  const now = sum(compared.map((p) => p.current[field]));
  return Math.round(((now - before) / before) * 100);
}

function totalsKpi(field: "reach" | "views" | "engagements", label: string) {
  const split = platforms.value.map((p) => ({
    platform: p.platform,
    share: p.current[field],
    value: formatCount(p.current[field]),
    change: change(p, field),
  }));
  const whole = sum(split.map((s) => s.share));
  const pct = totalChange(field);
  return {
    label,
    value: formatCount(whole),
    sub:
      pct == null
        ? __("Nothing to compare with yet")
        : __("{0}% on the previous period", `${pct > 0 ? "+" : ""}${pct}`),
    split,
    splitTotal: whole,
  };
}

// follows come from Facebook always, from Instagram only past 100 followers
const counted = computed(() =>
  platforms.value.filter((p) => p.follows_counted)
);
const followsNote = computed(() =>
  counted.value.length < platforms.value.length
    ? __("Instagram gives follows only from 100 followers.")
    : ""
);

const kpis = computed(() => {
  const withFollowers = platforms.value.filter((p) => p.followers != null);
  const followers = sum(withFollowers.map((p) => p.followers ?? 0));
  const net = sum(counted.value.map((p) => p.current.net_follows));
  const before = sum(counted.value.map((p) => p.followers_before ?? 0));
  const engagementRate = social.value?.engagement_rate;
  return [
    {
      label: __("Total followers"),
      value: withFollowers.length ? formatCount(followers) : "—",
      sub: !counted.value.length
        ? followsNote.value
        : before
        ? __(
            "{0} new followers, {1}% growth in the period",
            signed(net),
            String(rate(net, before))
          )
        : __("{0} new followers in the period", signed(net)),
      split: platforms.value.map((p) => ({
        platform: p.platform,
        share: p.followers ?? 0,
        value: p.followers == null ? "—" : formatCount(p.followers),
        change: p.follows_counted
          ? {
              direction: direction(p.current.net_follows),
              text: signed(p.current.net_follows),
            }
          : null,
      })),
      splitTotal: followers,
    },
    totalsKpi("reach", __("Reach")),
    totalsKpi("views", __("Views")),
    totalsKpi("engagements", __("Engagements")),
    {
      // over the posts, so it isn't engagements divided by reach above
      label: __("Engagement rate"),
      value: engagementRate == null ? "—" : `${engagementRate}%`,
      sub: __("Interactions on posts per person they reached"),
      split: platforms.value.map((p) => ({
        platform: p.platform,
        share: 0,
        value: p.engagement_rate == null ? "—" : `${p.engagement_rate}%`,
        change: null,
      })),
      splitTotal: 0,
    },
  ];
});

const summaryText = computed(() => {
  const reach = sum(platforms.value.map((p) => p.current.reach));
  const pct = totalChange("reach");
  const parts = [
    pct == null
      ? __("The accounts reached {0} people.", formatCount(reach))
      : __(
          "The accounts reached {0} people, {1}% on the previous period.",
          formatCount(reach),
          `${pct > 0 ? "+" : ""}${pct}`
        ),
  ];
  const lead = [...platforms.value].sort(
    (a, b) => b.current.reach - a.current.reach
  )[0];
  if (platforms.value.length > 1 && reach)
    parts.push(
      __(
        "{0} gave {1}% of it.",
        __(lead.platform),
        String(percent(lead.current.reach, reach))
      )
    );
  const top = social.value?.by_engagement[0];
  if (top?.interactions)
    parts.push(
      __(
        "The top post, on {0}, had {1} engagements.",
        __(top.platform),
        formatCount(top.interactions)
      )
    );
  return parts.join(" ");
});

// -- the daily charts

const dailyReach = computed<WeekLine[]>(() =>
  platforms.value.map((p) => ({
    name: __(p.platform),
    values: series(p.platform)?.reach ?? [],
    color: PLATFORM_COLORS[p.platform],
  }))
);
// Meta's daily engagements count every interaction on the account, also on older posts,
// so a day that reached 1 person with 6 interactions read as 600%: such days are a gap
const dailyRate = computed<WeekLine[]>(() =>
  platforms.value.map((p) => {
    const s = series(p.platform);
    return {
      name: __(p.platform),
      values: (s?.engagements ?? []).map((n, i) =>
        s.reach[i] >= MIN_RATE_REACH ? rate(n, s.reach[i]) : null
      ),
      color: PLATFORM_COLORS[p.platform],
    };
  })
);
const growth = computed<WeekLine[]>(() =>
  counted.value.map((p) => {
    const s = series(p.platform);
    let running = 0;
    return {
      name: __(p.platform),
      values: s.follows.map((n, i) => (running += n - s.unfollows[i])),
      color: PLATFORM_COLORS[p.platform],
    };
  })
);
const weekly = computed(() => {
  const weekOf = days.value.map((day) =>
    mondayOf(dayjs(day)).format("YYYY-MM-DD")
  );
  const weeks = [...new Set(weekOf)];
  return {
    categories: weeks.map((week) => dayjs(week).format("D MMM")),
    series: counted.value.map<BarSeries>((p) => {
      const values = weeks.map(() => 0);
      series(p.platform).follows.forEach(
        (n, i) => (values[weeks.indexOf(weekOf[i])] += n)
      );
      return {
        name: __(p.platform),
        values,
        color: PLATFORM_COLORS[p.platform],
      };
    }),
  };
});

// -- the posts

const formats = computed(() => {
  const rows = social.value?.formats ?? [];
  const kinds = [...new Set(rows.map((r) => r.kind))];
  const shown = platforms.value.filter((p) =>
    rows.some((r) => r.platform === p.platform)
  );
  return {
    categories: kinds.map((kind) => __(kind)),
    series: shown.map<BarSeries>((p) => ({
      name: __(p.platform),
      values: kinds.map(
        (kind) =>
          rows.find((r) => r.platform === p.platform && r.kind === kind)
            ?.rate ?? 0
      ),
      color: PLATFORM_COLORS[p.platform],
    })),
    height: kinds.length * shown.length > 6 ? "h-72" : "h-56",
  };
});

const interactions = computed(() =>
  (
    [
      [__("Likes"), "likes"],
      [__("Comments"), "comments"],
      [__("Shares"), "shares"],
      [__("Saves"), "saves"],
    ] as const
  ).map(([label, field]) => ({
    label,
    cells: platforms.value.map((p) => {
      const c = p.content;
      return {
        platform: p.platform,
        na:
          field === "saves" && p.platform === "Facebook"
            ? __("Facebook doesn't count saves")
            : "",
        count: c[field],
        share: percent(c[field], c.likes + c.comments + c.shares + c.saves),
      };
    }),
  }))
);

function postTitle(post: Post) {
  return post.caption?.trim() || __("Untitled {0}", __(post.kind || "post"));
}

// N/A cells say why on hover; the reasons are written out too, once each
const profileNotes = computed(() => [
  ...new Set(
    platforms.value.flatMap((p) =>
      PROFILE_ACTIONS.filter((a) => p.unavailable[a.field]).map(
        (a) => `${__(p.platform)}, ${a.label}: ${p.unavailable[a.field]}`
      )
    )
  ),
]);

// -- best time to post

function slotLabel(slot: number, range = false) {
  const hours = social.value?.best_times.slot_hours ?? 3;
  const from = dayjs()
    .startOf("day")
    .add(slot * hours, "hour");
  return range
    ? `${from.format("HH:mm")}–${from.add(hours, "hour").format("HH:mm")}`
    : from.format("HH");
}
const bestTime = computed(() => {
  const times = social.value?.best_times;
  const slots = [...Array(Math.ceil(24 / (times?.slot_hours ?? 3))).keys()];
  const found = times?.slots ?? [];
  const top = Math.max(0, ...found.map((s) => s.rate));
  const grid = WEEKDAYS.map((_, weekday) =>
    slots.map((slot) => {
      const cell = found.find((s) => s.weekday === weekday && s.slot === slot);
      if (!cell) return null;
      return {
        ...cell,
        level: top ? Math.min(3, Math.floor((cell.rate / top) * 4)) : 0,
      };
    })
  );
  const best = [...found].sort((a, b) => b.rate - a.rate)[0] ?? null;
  return { slots, grid, best };
});
const bestTimeHint = computed(() => {
  const since = social.value?.best_times.since;
  return since
    ? __(
        "The average engagement rate of the posts made in each slot since {0}",
        dayjs(since).format("D MMM YYYY")
      )
    : "";
});

// -- the audience

const audience = computed(() => social.value?.audience.Instagram ?? null);
const audienceMissing = computed(
  () =>
    social.value?.audience_unavailable.Instagram ??
    __("Instagram hasn't given this yet.")
);
const audienceNote = computed(
  () => social.value?.audience_unavailable.Facebook
);

function entries(values: Record<string, number> | undefined) {
  return Object.entries(values ?? {});
}
const audienceDonuts = computed(() => {
  const age = entries(audience.value?.age)
    .sort(([a], [b]) => a.localeCompare(b))
    .map<DonutPart>(([label, value], i) => ({
      label,
      value,
      color: AGE_COLORS[i % AGE_COLORS.length],
    }));
  const gender = entries(audience.value?.gender).map<DonutPart>(
    ([key, value]) => ({
      label: GENDERS[key]?.label ?? key,
      value,
      color: GENDERS[key]?.color ?? "--ink-gray-4",
    })
  );
  return [
    { title: __("Audience by age"), parts: age },
    { title: __("Audience by gender"), parts: gender },
  ].map((donut) => {
    const total = sum(donut.parts.map((p) => p.value));
    const top = [...donut.parts].sort((a, b) => b.value - a.value)[0];
    return {
      ...donut,
      total,
      value: top ? `${percent(top.value, total)}%` : "",
      caption: top?.label ?? "",
    };
  });
});
const cities = computed(() => {
  const all = entries(audience.value?.city).sort(([, a], [, b]) => b - a);
  const total = sum(all.map(([, v]) => v));
  const top = all[0]?.[1] ?? 0;
  return all.slice(0, TOP_CITIES).map(([label, value]) => ({
    // Meta writes "Kochi, Kerala"; the city is enough here
    label: label.split(",")[0],
    value,
    share: percent(value, total),
    bar: percent(value, top),
  }));
});

// -- the content calendar

const deliveryCounts = computed(() => {
  const { summary, tasks } = calendar.value;
  return [
    { label: __("Due"), value: summary.posts },
    { label: __("Published"), value: summary.published },
    {
      label: __("On time"),
      value: summary.on_time_pct == null ? "—" : `${summary.on_time_pct}%`,
    },
    {
      label: __("Missed"),
      value: summary.missed,
      attention: summary.missed > 0,
    },
    { label: __("Still to come"), value: summary.upcoming },
    { label: __("Open tasks"), value: tasks.pending },
    {
      label: __("Overdue tasks"),
      value: tasks.overdue,
      attention: tasks.overdue > 0,
    },
  ];
});

const approvalStages = computed(() =>
  [
    { key: "in_production", label: __("In production") },
    { key: "with_client", label: __("Waiting on the client") },
    { key: "changes_requested", label: __("Changes requested") },
    { key: "approved", label: __("Approved or scheduled") },
    { key: "published", label: __("Published") },
  ].map((stage) => ({
    ...stage,
    value: calendar.value.approvals[stage.key] ?? 0,
  }))
);
</script>
