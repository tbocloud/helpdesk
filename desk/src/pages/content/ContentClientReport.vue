<template>
  <div class="flex h-full flex-col">
    <LayoutHeader>
      <template #left-header>
        <nav
          class="flex min-w-0 items-center gap-1.5 text-lg font-bold"
          :aria-label="__('Breadcrumb')"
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
          <span class="truncate text-ink-gray-9">{{
            __("Client report")
          }}</span>
        </nav>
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
      </template>
    </LayoutHeader>

    <div class="relative flex-1 overflow-auto">
      <div
        class="mx-auto flex w-full max-w-[1400px] flex-col gap-4 px-4 pb-8 pt-4 md:px-8"
      >
        <!-- the client, the period, and in one sentence how it went -->
        <section
          class="flex flex-col gap-6 rounded-2xl bg-brand p-6 text-brand-on md:p-8"
          :aria-labelledby="ids.title"
        >
          <div class="flex flex-wrap items-start justify-between gap-4">
            <div class="flex min-w-0 flex-col gap-2">
              <h1
                :id="ids.title"
                class="text-2xl font-bold tracking-[-0.02em] md:text-[34px] md:leading-tight"
              >
                {{ title }}
              </h1>
              <p
                v-if="subtitle"
                class="flex flex-wrap items-center gap-2 text-sm opacity-90"
              >
                <span
                  v-if="platforms.length"
                  class="inline-flex items-center gap-1 rounded-full px-2 py-1"
                  :style="ON_BRAND.tile"
                >
                  <span
                    v-for="p in platforms"
                    :key="p.platform"
                    class="grid size-5 place-items-center rounded-full bg-surface-base"
                  >
                    <ChannelIcon :channel="p.platform" class="size-3.5" />
                  </span>
                </span>
                {{ subtitle }}
              </p>
            </div>
            <div class="flex shrink-0 flex-wrap gap-2">
              <button
                type="button"
                class="inline-flex h-9 items-center gap-2 rounded-lg border px-3 text-sm font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                :style="ON_BRAND.tile"
                @click="copyLink"
              >
                <LucideShare class="size-4" aria-hidden="true" />
                {{ __("Share link") }}
              </button>
              <button
                type="button"
                class="inline-flex h-9 items-center gap-2 rounded-lg bg-surface-base px-3 text-sm font-medium text-ink-gray-9 hover:bg-surface-gray-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight disabled:opacity-50"
                :disabled="!data?.report"
                :title="
                  __('Download this report as a PDF to send to the client')
                "
                @click="state.downloadPdf"
              >
                <LucideDownload class="size-4" aria-hidden="true" />
                {{ __("Download PDF") }}
              </button>
            </div>
          </div>

          <div
            v-if="glance"
            class="grid grid-cols-1 items-end gap-6 lg:grid-cols-[minmax(0,1fr)_auto]"
          >
            <div class="flex max-w-2xl flex-col gap-2">
              <h2
                class="text-xs font-bold uppercase tracking-[0.12em] opacity-80"
              >
                {{ __("At a glance") }}
              </h2>
              <p class="text-lg font-semibold leading-snug md:text-xl">
                {{ glance }}
              </p>
            </div>
            <dl
              v-if="heroTiles.length"
              class="grid grid-cols-1 gap-3 sm:grid-cols-3 lg:w-[34rem]"
            >
              <div
                v-for="tile in heroTiles"
                :key="tile.label"
                class="flex flex-col gap-1 rounded-xl border p-4"
                :style="ON_BRAND.tile"
              >
                <dt class="text-sm opacity-85">{{ tile.label }}</dt>
                <dd class="font-mono text-3xl font-bold tabular-nums">
                  {{ tile.value }}
                </dd>
                <dd
                  v-if="tile.change"
                  class="inline-flex w-fit items-center gap-1 rounded-md px-1.5 py-0.5 font-mono text-xs font-semibold tabular-nums"
                  :style="ON_BRAND.chip"
                >
                  <component
                    :is="tile.change.icon"
                    class="size-3"
                    aria-hidden="true"
                  />
                  <span class="sr-only">{{ tile.change.words }}</span>
                  {{ tile.change.text }}
                </dd>
                <dd
                  v-else-if="tile.post"
                  class="inline-flex w-fit items-center gap-1 rounded-md px-1.5 py-0.5 text-xs font-semibold"
                  :style="ON_BRAND.chip"
                >
                  <span
                    class="grid size-4 place-items-center rounded-full bg-surface-base"
                  >
                    <ChannelIcon :channel="tile.post.platform" class="size-3" />
                  </span>
                  {{ __(tile.post.kind || "Post") }}
                </dd>
              </div>
            </dl>
          </div>
        </section>

        <SocialReportFilters :state="state">
          <span
            v-if="comparedWith"
            class="pb-2.5 text-[13px] text-ink-gray-6"
            >{{ comparedWith }}</span
          >
          <span
            v-if="syncedText"
            class="inline-flex items-center gap-1.5 pb-2.5 text-[13px] text-ink-gray-6 md:ml-auto"
          >
            <LucideCircleCheck
              class="size-3.5 text-success"
              aria-hidden="true"
            />
            {{ syncedText }}
          </span>
        </SocialReportFilters>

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
          class="grid grid-cols-1 gap-3 lg:grid-cols-3"
          aria-busy="true"
        >
          <div
            v-for="i in 3"
            :key="i"
            class="h-44 animate-pulse rounded-xl bg-surface-gray-3"
          />
          <div
            class="h-72 animate-pulse rounded-xl bg-surface-gray-3 lg:col-span-3"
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
              v-if="attention.length"
              class="flex flex-col gap-3"
              :aria-labelledby="ids.attention"
            >
              <h2
                :id="ids.attention"
                class="flex items-center gap-2 text-lg font-semibold text-ink-gray-9"
              >
                {{ __("Needs attention") }}
                <span
                  class="rounded-md bg-danger-soft px-1.5 font-mono text-xs tabular-nums text-danger"
                  >{{ attention.length }}</span
                >
              </h2>
              <ul class="grid grid-cols-1 gap-3 md:grid-cols-3">
                <li v-for="item in attention" :key="item.key">
                  <router-link
                    :to="item.to"
                    class="flex h-full items-center gap-4 rounded-xl border border-outline-gray-2 bg-surface-base p-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                    :style="{ '--accent': `var(${item.accent})` }"
                  >
                    <span
                      class="grid size-12 shrink-0 place-items-center rounded-lg font-mono text-xl font-bold tabular-nums"
                      :class="item.badge"
                      >{{ item.count }}</span
                    >
                    <span class="flex min-w-0 flex-col gap-0.5">
                      <span class="font-semibold text-ink-gray-9">{{
                        item.title
                      }}</span>
                      <span class="text-sm text-ink-gray-6"
                        >{{ item.action }} →</span
                      >
                    </span>
                  </router-link>
                </li>
              </ul>
            </section>

            <template v-if="social">
              <!-- the account's numbers in three groups -->
              <div class="grid grid-cols-1 gap-4 lg:grid-cols-3">
                <section
                  v-for="group in groups"
                  :key="group.title"
                  class="flex flex-col gap-4 rounded-xl border border-outline-gray-2 bg-surface-base p-5"
                  :aria-label="group.title"
                >
                  <h2
                    class="flex items-center gap-2 text-base font-semibold text-ink-gray-9"
                  >
                    <component
                      :is="group.icon"
                      class="size-4 text-ink-gray-6"
                      aria-hidden="true"
                    />
                    {{ group.title }}
                  </h2>
                  <dl
                    class="grid gap-4"
                    :class="
                      group.metrics.length > 2 ? 'grid-cols-3' : 'grid-cols-2'
                    "
                  >
                    <div
                      v-for="metric in group.metrics"
                      :key="metric.label"
                      class="flex min-w-0 flex-col gap-1"
                    >
                      <dt class="truncate text-sm text-ink-gray-6">
                        {{ metric.label }}
                      </dt>
                      <dd
                        class="font-mono text-3xl font-bold tabular-nums tracking-[-0.02em] text-ink-gray-9"
                      >
                        {{ metric.value }}
                      </dd>
                      <dd
                        v-if="metric.change"
                        class="inline-flex w-fit items-center gap-1 rounded-md px-1.5 py-0.5 font-mono text-xs font-semibold tabular-nums"
                        :class="CHANGE_CLASSES[metric.change.direction]"
                      >
                        <component
                          :is="metric.change.icon"
                          class="size-3"
                          aria-hidden="true"
                        />
                        <span class="sr-only">{{ metric.change.words }}</span>
                        {{ metric.change.text }}
                      </dd>
                      <dd v-if="metric.sub" class="text-xs text-ink-gray-6">
                        {{ metric.sub }}
                      </dd>
                    </div>
                  </dl>
                  <div
                    v-if="group.split || group.note"
                    class="mt-auto flex flex-col gap-2 border-t border-outline-gray-1 pt-3"
                  >
                    <template v-if="group.split">
                      <div
                        class="flex items-center justify-between gap-2 text-sm text-ink-gray-7"
                      >
                        <span
                          v-for="part in group.split"
                          :key="part.platform"
                          class="inline-flex items-center gap-1.5"
                        >
                          <ChannelIcon
                            :channel="part.platform"
                            class="size-3.5"
                          />
                          {{ __(part.platform) }}
                          <span
                            class="font-mono tabular-nums text-ink-gray-9"
                            >{{ formatCount(part.value) }}</span
                          >
                        </span>
                      </div>
                      <div
                        class="flex h-1.5 gap-0.5 overflow-hidden rounded-full bg-surface-gray-2"
                        aria-hidden="true"
                      >
                        <span
                          v-for="part in group.split"
                          :key="part.platform"
                          :style="{
                            width: `${percent(part.value, group.splitTotal)}%`,
                            background: cssColor(
                              PLATFORM_COLORS[part.platform]
                            ),
                          }"
                        />
                      </div>
                    </template>
                    <p v-if="group.note" class="text-sm text-ink-gray-6">
                      {{ group.note }}
                    </p>
                  </div>
                </section>
              </div>

              <section
                class="flex flex-col gap-4 rounded-xl border border-outline-gray-2 bg-surface-base p-5"
                :aria-labelledby="ids.daily"
              >
                <div class="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h2
                      :id="ids.daily"
                      class="text-base font-semibold text-ink-gray-9"
                    >
                      {{ __("{0} by day", currentMetricLabel) }}
                    </h2>
                    <p class="text-p-sm text-ink-gray-6">{{ metricHint }}</p>
                  </div>
                  <div class="flex flex-wrap items-center gap-4">
                    <ul
                      class="flex items-center gap-4"
                      :aria-label="__('Legend')"
                    >
                      <li
                        v-for="p in platforms"
                        :key="p.platform"
                        class="inline-flex items-center gap-1.5 text-sm text-ink-gray-7"
                      >
                        <span
                          class="h-0.5 w-3 rounded-full"
                          :style="{
                            background: cssColor(PLATFORM_COLORS[p.platform]),
                          }"
                          aria-hidden="true"
                        />
                        <ChannelIcon :channel="p.platform" class="size-3.5" />
                        {{ __(p.platform) }}
                      </li>
                    </ul>
                    <TabButtons
                      :model-value="metric"
                      :aria-label="__('Number to show')"
                      :options="metricOptions"
                      @update:model-value="metric = $event"
                    />
                  </div>
                </div>
                <WeekLineChart
                  v-if="social.days.length && hasDaily"
                  :days="social.days"
                  :series="chartSeries"
                  :label="__('{0} per day', currentMetricLabel)"
                  :notes="dayNotes"
                  day-format="D MMM"
                  area
                  height="h-64"
                  hide-legend
                />
                <p v-else class="py-14 text-center text-p-sm text-ink-gray-6">
                  {{ __("No numbers from Meta for these days yet.") }}
                </p>
              </section>

              <div class="grid grid-cols-1 gap-4 lg:grid-cols-2">
                <section
                  class="flex flex-col gap-4 rounded-xl border border-outline-gray-2 bg-surface-base p-5"
                  :aria-labelledby="ids.content"
                >
                  <div>
                    <h2
                      :id="ids.content"
                      class="text-base font-semibold text-ink-gray-9"
                    >
                      {{ __("What the posts added up to") }}
                    </h2>
                    <p class="text-p-sm text-ink-gray-6">
                      {{
                        __(
                          "Facebook counts all reactions as likes; only Instagram counts saves."
                        )
                      }}
                    </p>
                  </div>
                  <dl class="grid grid-cols-2 gap-3 sm:grid-cols-3">
                    <div
                      v-for="item in contentCounts"
                      :key="item.label"
                      class="flex flex-col gap-1 rounded-xl bg-surface-gray-1 px-4 py-3"
                    >
                      <dt class="text-sm text-ink-gray-6">{{ item.label }}</dt>
                      <dd
                        class="font-mono text-2xl font-bold tabular-nums text-ink-gray-9"
                      >
                        {{ item.value }}
                      </dd>
                    </div>
                  </dl>
                </section>

                <section
                  class="flex flex-col gap-4 rounded-xl border border-outline-gray-2 bg-surface-base p-5"
                  :aria-labelledby="ids.kinds"
                >
                  <div>
                    <h2
                      :id="ids.kinds"
                      class="text-base font-semibold text-ink-gray-9"
                    >
                      {{ __("What works best") }}
                    </h2>
                    <p class="text-p-sm text-ink-gray-6">
                      {{ __("Average reach per post, by format") }}
                    </p>
                  </div>
                  <p
                    v-if="!social.kinds.length"
                    class="py-6 text-center text-p-sm text-ink-gray-6"
                  >
                    {{ __("No posts in this period.") }}
                  </p>
                  <template v-else>
                    <ul class="flex flex-col gap-3">
                      <li
                        v-for="kind in social.kinds"
                        :key="kind.kind"
                        class="flex flex-col gap-1.5"
                      >
                        <div
                          class="flex items-baseline justify-between gap-2 text-sm"
                        >
                          <span class="text-ink-gray-9">
                            <b class="font-semibold">{{ __(kind.kind) }}</b>
                            <span class="text-ink-gray-6">
                              ·
                              {{
                                kind.posts === 1
                                  ? __("1 post")
                                  : __("{0} posts", String(kind.posts))
                              }}
                            </span>
                          </span>
                          <b
                            class="font-mono font-semibold tabular-nums text-ink-gray-9"
                            >{{ formatCount(kind.average_reach) }}</b
                          >
                        </div>
                        <span
                          class="h-2 overflow-hidden rounded-full bg-surface-gray-2"
                          aria-hidden="true"
                        >
                          <span
                            class="block h-full rounded-full bg-brand"
                            :style="{
                              width: `${percent(
                                kind.average_reach,
                                topKindReach
                              )}%`,
                            }"
                          />
                        </span>
                      </li>
                    </ul>
                    <p
                      v-if="tip"
                      class="rounded-xl bg-brand-soft px-4 py-3 text-p-sm text-ink-gray-8"
                    >
                      <b class="font-semibold">{{ __("Tip:") }}</b> {{ tip }}
                    </p>
                  </template>
                </section>
              </div>

              <section
                class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-5"
                :aria-labelledby="ids.posts"
              >
                <div>
                  <h2
                    :id="ids.posts"
                    class="text-base font-semibold text-ink-gray-9"
                  >
                    {{ __("Top posts") }}
                  </h2>
                  <p class="text-p-sm text-ink-gray-6">{{ postsHint }}</p>
                </div>
                <p
                  v-if="!topPosts.length"
                  class="py-10 text-center text-p-sm text-ink-gray-6"
                >
                  {{ __("Nothing was posted in this period.") }}
                </p>
                <div v-else class="overflow-x-auto">
                  <table class="w-full min-w-[640px] text-sm">
                    <thead>
                      <tr class="text-left text-sm text-ink-gray-6">
                        <th scope="col" class="pb-2 font-medium">
                          {{ __("Post") }}
                        </th>
                        <th scope="col" class="w-32 pb-2 font-medium">
                          {{ __("Format") }}
                        </th>
                        <th
                          scope="col"
                          class="w-24 pb-2 text-right font-medium"
                        >
                          {{ __("Reach") }}
                        </th>
                        <th
                          scope="col"
                          class="w-28 pb-2 text-right font-medium"
                        >
                          {{ __("Interactions") }}
                        </th>
                        <th scope="col" class="w-12 pb-2">
                          <span class="sr-only">{{ __("Open") }}</span>
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr
                        v-for="post in topPosts"
                        :key="post.name"
                        class="border-t border-outline-gray-1"
                      >
                        <td class="py-3 pr-4">
                          <div class="flex items-center gap-3">
                            <div
                              class="grid size-14 shrink-0 place-items-center overflow-hidden rounded-lg bg-surface-gray-2"
                            >
                              <img
                                v-if="
                                  post.thumbnail_url &&
                                  !brokenImages.has(post.name)
                                "
                                :src="post.thumbnail_url"
                                alt=""
                                class="size-full object-cover"
                                loading="lazy"
                                referrerpolicy="no-referrer"
                                @error="brokenImages.add(post.name)"
                              />
                              <component
                                :is="KIND_ICONS[post.kind ?? ''] || LucideImage"
                                v-else
                                class="size-5 text-ink-gray-5"
                                aria-hidden="true"
                              />
                            </div>
                            <div class="flex min-w-0 flex-col gap-1">
                              <p
                                class="line-clamp-2 font-medium"
                                :class="
                                  post.caption
                                    ? 'text-ink-gray-9'
                                    : 'text-ink-gray-6'
                                "
                              >
                                {{ post.caption || __("No caption") }}
                              </p>
                              <p
                                class="flex flex-wrap items-center gap-1.5 text-xs text-ink-gray-6"
                              >
                                <ChannelIcon
                                  :channel="post.platform"
                                  class="size-3.5"
                                />
                                {{ __(post.platform) }} ·
                                {{
                                  dateFormat(post.posted_on, "D MMM, h:mm a")
                                }}
                                <template v-if="post.content_post">
                                  ·
                                  <router-link
                                    :to="{
                                      name: 'ContentCalendar',
                                      query: { post: post.content_post },
                                    }"
                                    class="rounded text-brand-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                                    >{{ __("In the calendar") }}</router-link
                                  >
                                </template>
                              </p>
                              <p
                                v-if="post.insights_note"
                                class="text-xs text-ink-gray-6"
                              >
                                {{ post.insights_note }}
                              </p>
                            </div>
                          </div>
                        </td>
                        <td class="py-3 pr-4">
                          <span
                            class="rounded-md bg-surface-gray-2 px-2 py-1 text-xs font-medium text-ink-gray-8"
                            >{{ __(post.kind || "Other") }}</span
                          >
                        </td>
                        <td
                          class="py-3 text-right font-mono font-semibold tabular-nums text-ink-gray-9"
                        >
                          {{ formatCount(post.reach) }}
                        </td>
                        <td
                          class="py-3 text-right font-mono tabular-nums text-ink-gray-8"
                        >
                          {{ formatCount(post.interactions) }}
                        </td>
                        <td class="py-3 text-right">
                          <a
                            v-if="post.permalink"
                            :href="post.permalink"
                            target="_blank"
                            rel="noopener noreferrer"
                            class="inline-grid size-8 place-items-center rounded-lg text-ink-gray-6 hover:bg-surface-gray-2 hover:text-ink-gray-9 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                            :aria-label="
                              __('Open the post on {0}', __(post.platform))
                            "
                          >
                            <LucideExternalLink
                              class="size-4"
                              aria-hidden="true"
                            />
                          </a>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </section>
            </template>

            <section
              class="flex flex-col gap-4 rounded-xl border border-outline-gray-2 bg-surface-base p-5"
              :aria-labelledby="ids.calendar"
            >
              <div class="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h2
                    :id="ids.calendar"
                    class="text-base font-semibold text-ink-gray-9"
                  >
                    {{ __("Content calendar") }}
                  </h2>
                  <p class="text-p-sm text-ink-gray-6">
                    {{
                      __(
                        "{0} posts due in this period: where each one stands",
                        String(calendar.summary.posts)
                      )
                    }}
                  </p>
                </div>
                <router-link
                  :to="calendarLink()"
                  class="rounded text-sm font-semibold text-brand-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                  >{{ __("Open calendar") }} →</router-link
                >
              </div>
              <p
                v-if="!calendar.summary.posts"
                class="py-6 text-center text-p-sm text-ink-gray-6"
              >
                {{ __("No posts were due in this period.") }}
              </p>
              <template v-else>
                <div
                  class="flex h-3 gap-0.5 overflow-hidden rounded-full bg-surface-gray-2"
                  aria-hidden="true"
                >
                  <span
                    v-for="stage in approvalStages"
                    :key="stage.key"
                    :style="{
                      width: `${percent(stage.value, calendar.summary.posts)}%`,
                      background: cssColor(stage.color),
                    }"
                  />
                </div>
                <ul
                  class="flex flex-wrap gap-x-6 gap-y-1"
                  :aria-label="__('Approval')"
                >
                  <li
                    v-for="stage in approvalStages"
                    :key="stage.key"
                    class="inline-flex items-center gap-1.5 text-sm text-ink-gray-7"
                  >
                    <span
                      class="size-2.5 rounded-sm"
                      :style="{ background: cssColor(stage.color) }"
                      aria-hidden="true"
                    />
                    {{ stage.label }}
                    <b
                      class="font-mono font-semibold tabular-nums text-ink-gray-9"
                      >{{ stage.value }}</b
                    >
                  </li>
                </ul>
                <dl
                  class="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6"
                >
                  <div
                    v-for="item in deliveryCounts"
                    :key="item.label"
                    class="flex flex-col gap-1 rounded-xl border px-4 py-3"
                    :class="
                      item.tone
                        ? TONE_TILES[item.tone]
                        : 'border-outline-gray-2 bg-surface-base'
                    "
                  >
                    <dt
                      class="text-sm"
                      :class="
                        item.tone ? TONE_INK[item.tone] : 'text-ink-gray-6'
                      "
                    >
                      {{ item.label }}
                    </dt>
                    <dd
                      class="font-mono text-2xl font-bold tabular-nums"
                      :class="
                        item.tone ? TONE_INK[item.tone] : 'text-ink-gray-9'
                      "
                    >
                      {{ item.value }}
                    </dd>
                  </div>
                </dl>
              </template>
            </section>

            <p class="text-xs text-ink-gray-6">
              <template v-if="social">
                {{ __("Social numbers from Meta, synced every night.") }}
                {{
                  __(
                    "Reach is added up day by day, so a person reached on two days counts twice. Meta can be up to two days late."
                  )
                }}
              </template>
              {{
                __(
                  "Changes are against the period of the same length just before."
                )
              }}
            </p>
          </div>
        </template>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import WeekLineChart, {
  type WeekLine,
} from "@/pages/sales-dashboard/WeekLineChart.vue";
import { cssColor, percent } from "@/pages/sales-dashboard/salesDashboard";
import { __ } from "@/translation";
import { dateFormat, errorText } from "@/utils";
import { Button, dayjs, TabButtons, toast } from "frappe-ui";
import { computed, reactive, ref, toRefs, useId, type Component } from "vue";
import LucideArrowDown from "~icons/lucide/arrow-down";
import LucideArrowUp from "~icons/lucide/arrow-up";
import LucideChevronRight from "~icons/lucide/chevron-right";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideDownload from "~icons/lucide/download";
import LucideExternalLink from "~icons/lucide/external-link";
import LucideEye from "~icons/lucide/eye";
import LucideFilm from "~icons/lucide/film";
import LucideGalleryHorizontal from "~icons/lucide/gallery-horizontal";
import LucideHeart from "~icons/lucide/heart";
import LucideImage from "~icons/lucide/image";
import LucideMinus from "~icons/lucide/minus";
import LucideRadio from "~icons/lucide/radio";
import LucideRefreshCw from "~icons/lucide/refresh-cw";
import LucideShare from "~icons/lucide/share";
import LucideText from "~icons/lucide/text";
import LucideUsers from "~icons/lucide/users";
import { formatCount } from "./boost";
import ChannelIcon from "./components/ChannelIcon.vue";
import MetaAccountNotices from "./components/MetaAccountNotices.vue";
import SocialReportFilters from "./components/SocialReportFilters.vue";
import {
  type Metric,
  type Platform,
  type PlatformSummary,
  type Post,
  type Totals,
} from "./socialReport";
import { useSocialReport } from "./useSocialReport";

// each platform keeps its own colour, and its icon or name is always beside it
const PLATFORM_COLORS: Record<Platform, string> = {
  Instagram: "--channel-instagram",
  Facebook: "--channel-facebook",
};
// the hero is brand-filled; its tiles and chips are the text colour, faint
const ON_BRAND = {
  tile: {
    background: "color-mix(in srgb, var(--on-brand) 10%, transparent)",
    borderColor: "color-mix(in srgb, var(--on-brand) 22%, transparent)",
  },
  chip: { background: "color-mix(in srgb, var(--on-brand) 16%, transparent)" },
};
type Direction = "up" | "down" | "flat";
// a change also carries an arrow and its sign, never its colour alone
const CHANGE_CLASSES: Record<Direction, string> = {
  up: "bg-success-soft text-success",
  down: "bg-danger-soft text-danger",
  flat: "bg-surface-gray-2 text-ink-gray-7",
};
const CHANGE_ICONS: Record<Direction, Component> = {
  up: LucideArrowUp,
  down: LucideArrowDown,
  flat: LucideMinus,
};
type Tone = "danger" | "warning";
const TONE_TILES: Record<Tone, string> = {
  danger: "border-transparent bg-danger-soft",
  warning: "border-transparent bg-warning-soft",
};
const TONE_INK: Record<Tone, string> = {
  danger: "text-danger",
  warning: "text-warning",
};
const KIND_ICONS: Record<string, Component> = {
  Image: LucideImage,
  Carousel: LucideGalleryHorizontal,
  Video: LucideFilm,
  Reel: LucideFilm,
  Story: LucideRadio,
  Text: LucideText,
};
// the server keeps more for the PDF
const VISIBLE_POSTS = 10;
// a format must reach this many times another's before the page suggests it
const TIP_RATIO = 1.5;

const ids = {
  title: useId(),
  attention: useId(),
  daily: useId(),
  content: useId(),
  kinds: useId(),
  posts: useId(),
  calendar: useId(),
};

// -- the client, the period and the report

const state = useSocialReport(
  ["this_week", "last_week", "this_month", "last_month"],
  "this_month"
);
const { report, data, social, accounts, syncable, syncing } = toRefs(state);
const calendar = computed(() => data.value!.report!.calendar);
const platforms = computed(() => social.value?.platforms ?? []);

function sum(values: number[]) {
  return values.reduce((n, v) => n + v, 0);
}
function total(field: keyof Totals) {
  return sum(platforms.value.map((p) => p.current[field]));
}

interface Change {
  direction: Direction;
  icon: Component;
  text: string;
  words: string;
  pct: number;
}
// only platforms with numbers in the period before: one connected since would
// otherwise read as growth
function change(field: keyof Totals): Change | null {
  const compared = platforms.value.filter((p) => p.previous);
  const before = sum(compared.map((p) => p.previous?.[field] ?? 0));
  if (!before) return null;
  const now = sum(compared.map((p) => p.current[field]));
  const pct = Math.round(((now - before) / before) * 100);
  const direction: Direction = pct > 0 ? "up" : pct < 0 ? "down" : "flat";
  return {
    direction,
    icon: CHANGE_ICONS[direction],
    text: `${Math.abs(pct)}%`,
    words: { up: __("up"), down: __("down"), flat: __("no change") }[direction],
    pct,
  };
}

// -- the hero

const title = computed(() => {
  const client = data.value?.selected;
  if (!client) return __("Client report");
  const from = dayjs(state.filters.from_date);
  const period = state.filters.period;
  const name =
    period === "this_month" || period === "last_month"
      ? __("{0} report", from.format("MMMM"))
      : period === "this_week" || period === "last_week"
      ? __("Week of {0}", from.format("D MMM"))
      : __("Report");
  return `${client} · ${name}`;
});

// a period still running is reported up to yesterday, the last day with numbers
const shownTo = computed(() => {
  const days = social.value?.days ?? [];
  return days.length ? days[days.length - 1] : state.filters.to_date;
});
const running = computed(() =>
  dayjs(state.filters.to_date).isAfter(dayjs(), "day")
);

const subtitle = computed(() => {
  if (!data.value?.report) return "";
  const from = dayjs(state.filters.from_date);
  const to = dayjs(running.value ? shownTo.value : state.filters.to_date);
  const range = `${from.format(
    from.month() === to.month() ? "D" : "D MMM"
  )} – ${to.format("D MMM YYYY")}`;
  const names = platforms.value.map((p) => __(p.platform));
  return [
    names.length === 2
      ? __("{0} and {1}", names[0], names[1])
      : names[0] ?? __("Content calendar"),
    running.value ? __("{0}, so far", range) : range,
  ].join(" · ");
});

const topPost = computed<Post | null>(() => social.value?.posts[0] ?? null);

function changeWords(label: string, c: Change | null) {
  if (!c) return "";
  if (c.direction === "flat") return __("{0} held steady", label);
  return c.direction === "up"
    ? __("{0} rose {1}%", label, String(c.pct))
    : __("{0} fell {1}%", label, String(-c.pct));
}

// a sentence from the numbers, never from a guess about why
const glance = computed(() => {
  if (!data.value?.report) return "";
  if (!social.value) {
    const s = calendar.value.summary;
    return s.posts
      ? __(
          "{0} posts were due: {1} published, {2} missed and {3} still to come.",
          String(s.posts),
          String(s.published),
          String(s.missed),
          String(s.upcoming)
        )
      : "";
  }
  const moves = [
    changeWords(__("Reach"), change("reach")),
    changeWords(__("engagements"), change("engagements")),
  ].filter(Boolean);
  const said =
    moves.length === 2
      ? __("{0} and {1} on the period before.", moves[0], moves[1])
      : moves.length
      ? __("{0} on the period before.", moves[0])
      : __("The accounts reached {0} people.", formatCount(total("reach")));
  const parts = [said.charAt(0).toUpperCase() + said.slice(1)];
  const top = topPost.value;
  if (top?.reach)
    parts.push(
      __(
        "The best post was a {0} on {1}, which reached {2} people.",
        __(top.kind || "post"),
        __(top.platform),
        formatCount(top.reach)
      )
    );
  return parts.join(" ");
});

const heroTiles = computed(() => {
  if (!social.value) return [];
  const tiles: {
    label: string;
    value: string;
    change?: Change | null;
    post?: Post;
  }[] = [
    {
      label: __("Reach"),
      value: formatCount(total("reach")),
      change: change("reach"),
    },
    {
      label: __("Engagements"),
      value: formatCount(total("engagements")),
      change: change("engagements"),
    },
  ];
  if (topPost.value)
    tiles.push({
      label: __("Best post reach"),
      value: formatCount(topPost.value.reach),
      post: topPost.value,
    });
  return tiles;
});

function copyLink() {
  navigator.clipboard
    .writeText(window.location.href)
    .then(() => toast.success(__("Link copied")))
    .catch(() => toast.error(__("Couldn't copy the link.")));
}

// -- the filter bar's extras

const comparedWith = computed(() => {
  const days = social.value?.days.length;
  if (!days) return "";
  const first = dayjs(state.filters.from_date);
  const from = first.subtract(days, "day");
  const to = first.subtract(1, "day");
  return __(
    "Compared with {0} – {1}",
    from.format(from.month() === to.month() ? "D" : "D MMM"),
    to.format("D MMM")
  );
});
const syncedText = computed(() => {
  const times = accounts.value
    .map((a) => a.insights_synced_on)
    .filter(Boolean) as string[];
  if (!times.length) return "";
  const last = dayjs(times.sort().pop());
  return last.isSame(dayjs(), "day")
    ? __("Synced from Meta today, {0}", last.format("HH:mm"))
    : __("Synced from Meta {0}", last.format("D MMM, HH:mm"));
});

// -- needs attention

function calendarLink(view?: "tasks") {
  return {
    name: "ContentCalendar",
    query: {
      ...(data.value?.selected ? { customer: data.value.selected } : {}),
      ...(view ? { view } : {}),
    },
  };
}
const attention = computed(() => {
  if (!data.value?.report) return [];
  const { summary, approvals, tasks } = calendar.value;
  const waiting = approvals.with_client ?? 0;
  return [
    summary.missed && {
      key: "missed",
      count: summary.missed,
      title:
        summary.missed === 1
          ? __("Post missed its planned day")
          : __("Posts missed their planned day"),
      action: __("Reschedule in the calendar"),
      to: calendarLink(),
      badge: "bg-danger-soft text-danger",
      accent: "--danger",
    },
    waiting && {
      key: "waiting",
      count: waiting,
      title:
        waiting === 1
          ? __("Post waiting on client approval")
          : __("Posts waiting on client approval"),
      action: __("See them in the calendar"),
      to: calendarLink(),
      badge: "bg-warning-soft text-warning",
      accent: "--warning",
    },
    tasks.overdue && {
      key: "overdue",
      count: tasks.overdue,
      title: tasks.overdue === 1 ? __("Overdue task") : __("Overdue tasks"),
      action: __("Open in tasks"),
      to: calendarLink("tasks"),
      badge: "bg-warning-soft text-warning",
      accent: "--warning",
    },
  ].filter(Boolean) as {
    key: string;
    count: number;
    title: string;
    action: string;
    to: ReturnType<typeof calendarLink>;
    badge: string;
    accent: string;
  }[];
});

// -- the three groups

interface GroupMetric {
  label: string;
  value: string;
  change?: Change | null;
  sub?: string;
}

// a number a platform can't give shows N/A and why, never a 0 that isn't true
function eachPlatform(
  field: "profile_visits" | "link_clicks",
  label: string
): GroupMetric {
  const given = platforms.value.filter((p) => !p.unavailable[field]);
  if (!given.length) return { label, value: __("N/A") };
  return {
    label,
    value: formatCount(sum(given.map((p) => p.current[field]))),
    change: change(field),
  };
}

function splitOf(value: (p: PlatformSummary) => number) {
  if (platforms.value.length < 2) return null;
  return platforms.value.map((p) => ({
    platform: p.platform,
    value: value(p),
  }));
}

const groups = computed(() => {
  const withFollowers = platforms.value.filter((p) => p.followers != null);
  const counted = platforms.value.filter((p) => p.follows_counted);
  const net = sum(counted.map((p) => p.current.net_follows));
  const content = social.value?.content;
  const rate = social.value?.engagement_rate;
  const missing = (["profile_visits", "link_clicks"] as const).flatMap(
    (field) =>
      platforms.value
        .filter((p) => p.unavailable[field])
        .map((p) => p.unavailable[field])
  );
  const followerSplit = withFollowers.length
    ? platforms.value
        .map(
          (p) =>
            `${__(p.platform)} ${
              p.followers == null ? __("N/A") : formatCount(p.followers)
            }`
        )
        .join(" · ")
    : "";
  return [
    {
      title: __("Audience"),
      icon: LucideUsers,
      metrics: [
        {
          label: __("Followers"),
          value: withFollowers.length
            ? formatCount(sum(withFollowers.map((p) => p.followers ?? 0)))
            : "—",
          sub: platforms.value.length > 1 ? followerSplit : "",
        },
        counted.length
          ? {
              label: __("New followers"),
              value: `${net > 0 ? "+" : ""}${formatCount(net)}`,
              sub:
                counted.length < platforms.value.length
                  ? __("{0} only", __(counted[0].platform))
                  : __("Follows minus unfollows"),
            }
          : { label: __("New followers"), value: __("N/A") },
      ] as GroupMetric[],
      split: null,
      splitTotal: 0,
      note:
        counted.length < platforms.value.length
          ? __(
              "Instagram reports new follows only for accounts with 100+ followers."
            )
          : "",
    },
    {
      title: __("Visibility"),
      icon: LucideEye,
      metrics: [
        {
          label: __("Reach"),
          value: formatCount(total("reach")),
          change: change("reach"),
        },
        {
          label: __("Views"),
          value: formatCount(total("views")),
          change: change("views"),
        },
        {
          label: __("Video views"),
          value: formatCount(content?.video_views ?? 0),
          sub: content?.videos
            ? content.videos === 1
              ? __("1 Reel or video")
              : __("{0} Reels and videos", String(content.videos))
            : __("No Reels or videos"),
        },
      ] as GroupMetric[],
      split: splitOf((p) => p.current.reach),
      splitTotal: total("reach"),
      note: "",
    },
    {
      title: __("Engagement"),
      icon: LucideHeart,
      metrics: [
        {
          label: __("Engagements"),
          value: formatCount(total("engagements")),
          change: change("engagements"),
        },
        eachPlatform("profile_visits", __("Profile visits")),
        eachPlatform("link_clicks", __("Link clicks")),
      ] as GroupMetric[],
      split: null,
      splitTotal: 0,
      note: [
        rate == null
          ? ""
          : __("{0}% of people reached by posts interacted.", String(rate)),
        ...new Set(missing),
      ]
        .filter(Boolean)
        .join(" "),
    },
  ];
});

// -- the chart

const metric = ref<Metric>("reach");
const metricOptions = computed(() => [
  { label: __("Reach"), value: "reach" },
  { label: __("Views"), value: "views" },
  { label: __("Engagements"), value: "engagements" },
]);
const currentMetricLabel = computed(
  () => metricOptions.value.find((o) => o.value === metric.value)?.label ?? ""
);
const metricHint = computed(
  () =>
    ({
      reach: __("People who saw the content each day"),
      views: __("Times the content was played or shown each day"),
      engagements: __("Likes, comments, shares and saves each day"),
    }[metric.value])
);

const chartSeries = computed<WeekLine[]>(() =>
  platforms.value.map((p) => ({
    name: __(p.platform),
    values: social.value?.series[p.platform]?.[metric.value] ?? [],
    color: PLATFORM_COLORS[p.platform],
  }))
);
const hasDaily = computed(() =>
  chartSeries.value.some((line) => line.values.some((v) => v > 0))
);
// the posts of each day, under its numbers in the tooltip
const dayNotes = computed(() =>
  (social.value?.days ?? []).map((day) =>
    (social.value?.posts ?? [])
      .filter((p) => dayjs(p.posted_on).format("YYYY-MM-DD") === day)
      .map((p) =>
        __(
          "{0} posted {1}",
          __(p.kind || "Post"),
          dayjs(p.posted_on).format("h:mm a")
        )
      )
      .join(", ")
  )
);

// -- the posts

const contentCounts = computed(() => {
  const c = social.value?.content;
  return [
    { label: __("Posts"), value: formatCount(c?.posts ?? 0) },
    { label: __("Reels & videos"), value: formatCount(c?.videos ?? 0) },
    { label: __("Likes"), value: formatCount(c?.likes ?? 0) },
    { label: __("Comments"), value: formatCount(c?.comments ?? 0) },
    { label: __("Shares"), value: formatCount(c?.shares ?? 0) },
    { label: __("Saves"), value: formatCount(c?.saves ?? 0) },
  ];
});

const topKindReach = computed(() =>
  Math.max(0, ...(social.value?.kinds ?? []).map((k) => k.average_reach))
);
// only when one format clearly reached more per post than another
const tip = computed(() => {
  const kinds = [...(social.value?.kinds ?? [])].sort(
    (a, b) => b.average_reach - a.average_reach
  );
  if (kinds.length < 2) return "";
  const best = kinds[0];
  const least = kinds[kinds.length - 1];
  if (
    !least.average_reach ||
    best.average_reach < least.average_reach * TIP_RATIO
  )
    return "";
  return __(
    "{0} posts reached {1}× as many people as {2} posts, on average. Plan more {0} posts.",
    __(best.kind),
    (best.average_reach / least.average_reach).toFixed(1),
    __(least.kind)
  );
});

const topPosts = computed(
  () => social.value?.posts.slice(0, VISIBLE_POSTS) ?? []
);
const postsHint = computed(() => {
  const count = social.value?.post_count ?? 0;
  return count > topPosts.value.length
    ? __(
        "The {0} of {1} posts that reached most",
        String(topPosts.value.length),
        String(count)
      )
    : __("{0} posts this period, ranked by reach", String(count));
});

// thumbnails are Meta's links, which expire; an icon stands in for a broken one
const brokenImages = reactive(new Set<string>());

// -- the content calendar

const approvalStages = computed(() =>
  [
    {
      key: "in_production",
      label: __("In production"),
      color: "--ink-gray-4",
    },
    {
      key: "with_client",
      label: __("Waiting on the client"),
      color: "--warning",
    },
    {
      key: "changes_requested",
      label: __("Changes requested"),
      color: "--danger",
    },
    { key: "approved", label: __("Approved or scheduled"), color: "--info" },
    { key: "published", label: __("Published"), color: "--success" },
  ].map((stage) => ({
    ...stage,
    value: calendar.value.approvals[stage.key] ?? 0,
  }))
);

const deliveryCounts = computed(() => {
  const { summary, tasks } = calendar.value;
  return [
    { label: __("Due"), value: summary.posts },
    { label: __("Published"), value: summary.published },
    { label: __("Still to come"), value: summary.upcoming },
    {
      label: __("Missed"),
      value: summary.missed,
      tone: summary.missed ? ("danger" as const) : undefined,
    },
    { label: __("Open tasks"), value: tasks.pending },
    {
      label: __("Overdue tasks"),
      value: tasks.overdue,
      tone: tasks.overdue ? ("warning" as const) : undefined,
    },
  ];
});
</script>
