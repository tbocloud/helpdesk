<template>
  <aside
    id="nav-panel"
    :aria-label="__('Menu')"
    class="flex h-full shrink-0 flex-col border-e border-outline-gray-2 bg-surface-sidebar"
    :class="mobile ? 'min-w-0 flex-1' : 'w-[16.5rem]'"
  >
    <div class="flex shrink-0 flex-col gap-1 px-4 pt-5">
      <!-- the signed-in person; their account menu lives on the rail's avatar -->
      <div class="flex items-center gap-3 px-2 pb-4 pt-1">
        <span
          class="grid size-10 shrink-0 place-items-center overflow-hidden rounded-full bg-brand text-[14px] font-semibold text-brand-on"
          aria-hidden="true"
        >
          <img
            v-if="picture"
            :src="picture"
            alt=""
            class="size-full object-cover"
            @error="failed.push(picture)"
          />
          <template v-else>{{ initials }}</template>
        </span>
        <div class="flex min-w-0 flex-1 flex-col">
          <div
            class="truncate text-[15px] font-bold leading-5 text-ink-gray-9"
            :title="personName"
          >
            {{ personName }}
          </div>
          <div
            v-if="subLine"
            class="truncate text-[12px] text-ink-gray-6"
            :title="subLine"
          >
            {{ subLine }}
          </div>
        </div>
      </div>

      <DivisionSwitcher v-if="!isCustomerPortal" class="mb-2" />

      <button
        v-if="showSearch"
        type="button"
        class="mb-1 flex h-10 w-full items-center gap-2.5 rounded-[10px] border border-outline-gray-2 bg-surface-gray-1 px-3 text-start transition-colors hover:bg-surface-gray-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
        @click="emit('search')"
      >
        <LucideSearch
          class="size-4 shrink-0 text-ink-gray-6"
          aria-hidden="true"
        />
        <span class="flex-1 truncate text-[13px] text-ink-gray-6">
          {{ __("Search") }}
        </span>
        <kbd
          class="flex items-center gap-0.5 rounded-md border border-outline-gray-3 bg-surface-base px-1.5 py-px text-xs text-ink-gray-6"
        >
          <component
            :is="device.modifierIcon"
            class="size-3"
            aria-hidden="true"
          />
          K
        </kbd>
      </button>
    </div>

    <nav
      v-if="area"
      :aria-label="area.label"
      class="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 pb-2"
    >
      <div ref="list" class="relative">
        <!-- the highlights of the item and of its sub-page, gliding to the open page -->
        <span
          ref="itemPill"
          class="nav-pill rounded-[10px] bg-brand-soft before:absolute before:inset-y-2 before:start-0 before:w-[3px] before:rounded-e-full before:bg-brand"
          aria-hidden="true"
        />
        <span
          ref="childPill"
          class="nav-pill rounded-[10px] bg-brand-soft"
          aria-hidden="true"
        />
        <section
          v-for="(group, index) in area.groups"
          :key="`${area.id}-${index}`"
          class="relative mt-4 first:mt-1"
        >
          <h3
            v-if="group.label"
            data-row
            class="mb-1 px-3 text-[12px] font-semibold text-ink-gray-6"
          >
            {{ group.label }}
          </h3>
          <ul class="flex flex-col gap-0.5">
            <li v-for="item in group.items" :key="item.id" data-row>
              <div class="relative">
                <RouterLink
                  custom
                  :to="{ name: item.to, query: item.query }"
                  v-slot="{ href, navigate }"
                >
                  <a
                    :href="href"
                    :class="[
                      rowClass,
                      item.children?.length && 'pe-9',
                      isActive(item.id) || holdsPage(item)
                        ? activeClass
                        : idleClass,
                    ]"
                    :data-pill="
                      isActive(item.id) || holdsPage(item) ? 'item' : undefined
                    "
                    :aria-current="isActive(item.id) ? 'page' : undefined"
                    @click="navigate"
                  >
                    <component
                      :is="item.icon"
                      class="size-[18px] shrink-0"
                      aria-hidden="true"
                    />
                    <span class="flex-1 truncate">{{ item.label }}</span>
                    <span
                      v-if="badge(item.alertKey)"
                      class="rounded-full bg-surface-red-6 px-2 py-0.5 text-xs font-semibold tabular-nums text-white"
                      :aria-label="
                        __(
                          '{0} over the response target',
                          String(badge(item.alertKey))
                        )
                      "
                      :title="__('Over the response target')"
                    >
                      {{
                        badge(item.alertKey) > 99 ? "99+" : badge(item.alertKey)
                      }}
                    </span>
                    <span
                      v-if="badge(item.countKey)"
                      class="rounded-full bg-brand px-2 py-0.5 text-xs font-semibold tabular-nums text-brand-on"
                      :aria-label="
                        __('{0} waiting', String(badge(item.countKey)))
                      "
                    >
                      {{
                        badge(item.countKey) > 99 ? "99+" : badge(item.countKey)
                      }}
                    </span>
                  </a>
                </RouterLink>
                <!-- the item's own pages (an HR step's stages) fold open beneath it -->
                <button
                  v-if="item.children?.length"
                  type="button"
                  class="absolute end-1 top-1/2 flex size-7 -translate-y-1/2 items-center justify-center rounded-md text-ink-gray-5 hover:bg-surface-gray-4 hover:text-ink-gray-8 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                  :aria-expanded="sidebarStore.isFoldOpen(item.id)"
                  :aria-controls="`nav-fold-${item.id}`"
                  :aria-label="__('{0}: show its pages', item.label)"
                  @click="
                    sidebarStore.setFoldOpen(
                      item.id,
                      !sidebarStore.isFoldOpen(item.id)
                    )
                  "
                >
                  <LucideChevronRight
                    class="size-4 transition-transform motion-reduce:transition-none"
                    :class="sidebarStore.isFoldOpen(item.id) && 'rotate-90'"
                    aria-hidden="true"
                  />
                </button>
              </div>
              <Transition :css="false" @enter="unfold" @leave="foldUp">
                <ul
                  v-if="item.children?.length"
                  v-show="sidebarStore.isFoldOpen(item.id)"
                  :id="`nav-fold-${item.id}`"
                  class="mb-1.5 ms-5 mt-0.5 flex flex-col border-s border-outline-gray-3 ps-2.5"
                >
                  <li v-for="child in shownChildren(item)" :key="child.id">
                    <RouterLink
                      custom
                      :to="child.to"
                      v-slot="{ href, navigate }"
                    >
                      <a
                        :href="href"
                        :class="[
                          childClass,
                          isActive(child.id) ? activeClass : idleClass,
                        ]"
                        :data-pill="isActive(child.id) ? 'child' : undefined"
                        :aria-current="isActive(child.id) ? 'page' : undefined"
                        @click="navigate"
                      >
                        <span
                          class="size-1.5 shrink-0 rounded-full bg-brand transition-transform"
                          :class="!isActive(child.id) && 'scale-0'"
                          aria-hidden="true"
                        />
                        <span class="flex-1 truncate">{{ child.label }}</span>
                      </a>
                    </RouterLink>
                  </li>
                  <li v-if="moreCount(item)">
                    <button
                      type="button"
                      class="rounded-lg px-2.5 text-[12px] font-semibold text-brand-ink hover:bg-surface-gray-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                      :class="mobile ? 'min-h-11' : 'min-h-8'"
                      @click="showAll.push(item.id)"
                    >
                      {{ __("{0} more", String(moreCount(item))) }}
                    </button>
                  </li>
                </ul>
              </Transition>
            </li>

            <li v-for="tree in group.trees" :key="tree.id" data-row>
              <button
                type="button"
                :class="[rowClass, idleClass, 'w-full text-start']"
                :aria-expanded="sidebarStore.isTreeOpen(tree.id)"
                :aria-controls="`nav-tree-${tree.id}`"
                @click="
                  sidebarStore.setTreeOpen(
                    tree.id,
                    !sidebarStore.isTreeOpen(tree.id)
                  )
                "
              >
                <component
                  :is="tree.icon"
                  class="size-[18px] shrink-0"
                  aria-hidden="true"
                />
                <span class="flex-1 truncate">{{ tree.label }}</span>
                <LucideChevronRight
                  class="size-4 shrink-0 text-ink-gray-5 transition-transform motion-reduce:transition-none"
                  :class="sidebarStore.isTreeOpen(tree.id) && 'rotate-90'"
                  aria-hidden="true"
                />
              </button>
              <!-- the guide line runs down the left; each sub-item hangs off it with a dot -->
              <ul
                v-show="sidebarStore.isTreeOpen(tree.id)"
                :id="`nav-tree-${tree.id}`"
                class="ms-[1.15rem] mt-0.5 flex flex-col gap-0.5 border-s border-outline-gray-3 ps-2"
              >
                <li v-for="child in tree.children" :key="child.id">
                  <div class="group/child relative">
                    <RouterLink
                      custom
                      :to="child.to"
                      v-slot="{ href, navigate }"
                    >
                      <a
                        :href="href"
                        :class="[
                          rowClass,
                          'pe-9',
                          isActive(child.id) ? activeClass : idleClass,
                        ]"
                        :data-pill="isActive(child.id) ? 'item' : undefined"
                        :aria-current="isActive(child.id) ? 'page' : undefined"
                        @click="onChildClick(child, navigate, $event)"
                      >
                        <span
                          class="size-1.5 shrink-0 rounded-full"
                          :class="
                            isActive(child.id)
                              ? 'bg-brand'
                              : 'bg-surface-gray-5'
                          "
                          aria-hidden="true"
                        />
                        <span class="flex-1 truncate">{{ child.label }}</span>
                      </a>
                    </RouterLink>
                    <Dropdown
                      v-if="child.view"
                      side="right"
                      align="start"
                      :options="viewActions(child.view)"
                    >
                      <template #default="{ open }">
                        <Button
                          variant="ghost"
                          icon="lucide-more-horizontal"
                          class="absolute end-1 top-1/2 -translate-y-1/2 !size-6 rounded !text-ink-gray-7"
                          :class="
                            open
                              ? 'opacity-100'
                              : 'opacity-0 focus-visible:opacity-100 group-hover/child:opacity-100 [@media(pointer:coarse)]:opacity-100'
                          "
                          :aria-label="__('View options')"
                        />
                      </template>
                    </Dropdown>
                  </div>
                </li>
              </ul>
            </li>
          </ul>
        </section>
      </div>
    </nav>

    <div class="flex shrink-0 flex-col gap-2 px-4 pb-4 pt-2">
      <FollowUpStrip v-if="showFollowUps" :summary="followUps" compact />
      <slot name="footer" />
      <slot name="footer-items" />
    </div>
  </aside>
</template>

<script setup lang="ts">
import DivisionSwitcher from "@/components/layouts/DivisionSwitcher.vue";
import FollowUpStrip from "@/components/FollowUpStrip.vue";
import { useDevice } from "@/composables";
import { useAuthStore } from "@/stores/auth";
import { useSidebarStore } from "@/stores/sidebar";
import { __ } from "@/translation";
import { isCustomerPortal } from "@/utils";
import { Button, createResource, Dropdown } from "frappe-ui";
import { computed, nextTick, ref, watch } from "vue";
import LucideChevronRight from "~icons/lucide/chevron-right";
import LucideSearch from "~icons/lucide/search";
import type { NavArea, NavChild, NavItem } from "./navigation";
import { flowIn, foldUp, unfold, useSlidingPill } from "./useSlidingPill";

const props = defineProps<{
  area?: NavArea;
  /** id of the highlighted item or sub-item */
  activeId?: string | null;
  counts?: Record<string, any> | null;
  showSearch?: boolean;
  showFollowUps?: boolean;
  followUps?: any;
  viewActions: (view: any) => any[];
  mobile?: boolean;
}>();

const emit = defineEmits<{ (e: "search"): void }>();

const device = useDevice();
const authStore = useAuthStore();
const sidebarStore = useSidebarStore();

const rowClass = [
  "flex items-center gap-3 rounded-[10px] px-3 text-[12px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight",
  props.mobile ? "min-h-11" : "min-h-9",
].join(" ");
const childClass = [
  "flex items-center gap-2.5 rounded-[10px] px-2.5 text-[12px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight",
  props.mobile ? "min-h-11" : "min-h-8",
].join(" ");
// the fill is the sliding pill's
const activeClass = "font-semibold text-brand-ink";
const idleClass =
  "text-ink-gray-7 hover:bg-surface-gray-3 hover:text-ink-gray-9";

const isActive = (id: string) => props.activeId === id;
const badge = (key?: string): number =>
  key ? Number(props.counts?.[key] || 0) : 0;

function onChildClick(
  child: NavChild,
  navigate: (e: MouseEvent) => void,
  event: MouseEvent
) {
  child.onSelect?.();
  navigate(event);
}

const holdsPage = (item: NavItem) =>
  !!item.children?.some((child) => isActive(child.id));

// a long list opens with its first pages; the open page is always among them
const FIRST = 6;
const showAll = ref<string[]>([]);
function shownChildren(item: NavItem) {
  const all = item.children ?? [];
  if (all.length <= FIRST + 1 || showAll.value.includes(item.id)) return all;
  return all.filter((child, i) => i < FIRST || isActive(child.id));
}
const moreCount = (item: NavItem) =>
  (item.children?.length ?? 0) - shownChildren(item).length;

const list = ref<HTMLElement | null>(null);
const itemPill = ref<HTMLElement | null>(null);
const childPill = ref<HTMLElement | null>(null);
useSlidingPill(list, itemPill, "item");
useSlidingPill(list, childPill, "child");

// another area's pages arrive one after another
watch(
  () => props.area?.id,
  async () => {
    await nextTick();
    if (list.value) flowIn(list.value.querySelectorAll("[data-row]"), -14);
  }
);

// The person's title and picture are on their Employee record at the ERP site.
const employee = createResource({
  url: "helpdesk.api.my_employee.get_my_employee",
  cache: ["my-employee", authStore.userId],
  auto: !isCustomerPortal.value,
});
const personName = computed(() => authStore.userName || authStore.userId || "");
const initials = computed(() =>
  personName.value
    .split(/\s+/)
    .slice(0, 2)
    .map((word) => word[0] ?? "")
    .join("")
    .toUpperCase()
);
// the first picture that loads: the Employee's, then the account's
const failed = ref<string[]>([]);
const picture = computed(() =>
  [employee.data?.image, authStore.userImage].find(
    (src) => src && !failed.value.includes(src)
  )
);

const subLine = computed(() => {
  if (isCustomerPortal.value) return __("Customer portal");
  if (employee.data?.title) return employee.data.title;
  if (authStore.isSalesEmployee) return __("Sales");
  if (authStore.isContentTeam) return __("Content team");
  if (authStore.isDmEmployee) return __("Digital marketing");
  if (authStore.isErpOnly) return __("ERP");
  return authStore.userTeams?.[0] || "";
});
</script>
