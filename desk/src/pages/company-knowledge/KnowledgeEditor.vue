<template>
  <div class="flex min-h-0 flex-col">
    <div
      class="flex items-center gap-2 border-b border-outline-gray-2 px-4 py-3"
    >
      <Button
        class="md:hidden"
        variant="ghost"
        icon="arrow-left"
        :aria-label="__('Back')"
        @click="emit('back')"
      />
      <h2 class="min-w-0 truncate text-lg font-semibold text-ink-gray-9">
        {{ name ? form?.title || name : __("New item") }}
      </h2>
      <span v-if="name" class="shrink-0 text-xs text-ink-gray-5">{{
        name
      }}</span>
      <div v-if="editable" class="ml-auto flex shrink-0 gap-2">
        <Button
          v-if="name"
          variant="subtle"
          theme="red"
          :label="__('Delete')"
          @click="confirmDelete = true"
        />
        <Button
          variant="solid"
          :label="__('Save')"
          :loading="saving"
          :disabled="!dirty"
          @click="save"
        />
      </div>
    </div>

    <div v-if="loading" class="p-4 text-p-sm text-ink-gray-5">
      {{ __("Loading…") }}
    </div>
    <div
      v-else-if="loadError"
      class="m-4 rounded-lg bg-surface-red-1 px-3 py-2 text-p-sm text-ink-red-4"
    >
      {{ loadError }}
    </div>
    <div v-else-if="form" class="min-h-0 flex-1 overflow-y-auto">
      <div class="flex max-w-3xl flex-col gap-5 p-4">
        <div
          v-if="error"
          class="rounded-lg bg-surface-red-1 px-3 py-2 text-p-sm text-ink-red-4"
        >
          {{ error }}
        </div>
        <div v-if="name" class="flex flex-wrap items-center gap-1">
          <Badge
            :label="form.status === 'Published' ? __('Published') : __('Draft')"
            :theme="form.status === 'Published' ? 'green' : 'gray'"
            size="sm"
          />
          <Badge
            v-if="saved?.expired"
            :label="__('Ended: no longer used')"
            theme="red"
            size="sm"
          />
          <Badge
            v-else-if="saved?.expiring"
            :label="__('Ends soon')"
            theme="orange"
            size="sm"
          />
          <Badge
            v-if="saved?.review_due"
            :label="__('Review due')"
            theme="red"
            size="sm"
          />
          <span class="text-xs text-ink-gray-5">
            {{ searchLine }}
          </span>
        </div>

        <!-- what it is -->
        <div class="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <FormControl
            v-model="form.kind"
            type="select"
            :label="__('Kind')"
            :options="meta.kinds.map((k) => ({ label: __(k), value: k }))"
            :disabled="!editable"
          />
          <FormControl
            v-model="form.title"
            class="sm:col-span-2"
            :label="__('Title')"
            :placeholder="__('ERPNext training course fee')"
            :disabled="!editable"
          />
        </div>
        <FormControl
          v-model="form.text"
          type="textarea"
          :rows="7"
          :label="__('Text: what the AI may say')"
          :description="
            __(
              'Plain words, one fact. The AI answers only from this text, and gives a price only when the switch below allows it.'
            )
          "
          :disabled="!editable"
        />

        <!-- whom and when -->
        <div>
          <div class="mb-1.5 text-xs text-ink-gray-5">
            {{ __("For which purposes") }}
          </div>
          <div class="flex flex-wrap gap-3">
            <label class="flex items-center gap-1.5 text-p-sm text-ink-gray-8">
              <input
                type="checkbox"
                :checked="isAll"
                :disabled="!editable"
                @change="setAll"
              />
              {{ __("All") }}
            </label>
            <label
              v-for="p in meta.purposes"
              :key="p"
              class="flex items-center gap-1.5 text-p-sm text-ink-gray-8"
            >
              <input
                type="checkbox"
                :checked="!isAll && chosen.includes(p)"
                :disabled="!editable"
                @change="toggle(p)"
              />
              {{ __(p) }}
            </label>
          </div>
        </div>
        <div class="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <FormControl
            v-model="form.valid_from"
            type="date"
            :label="__('Valid from')"
            :disabled="!editable"
          />
          <FormControl
            v-model="form.valid_to"
            type="date"
            :label="__('Valid to')"
            :description="__('After this day it drops out by itself.')"
            :disabled="!editable"
          />
          <FormControl
            v-model="form.status"
            type="select"
            :label="__('Status')"
            :options="[
              { label: __('Draft'), value: 'Draft' },
              { label: __('Published'), value: 'Published' },
            ]"
            :disabled="!editable"
          />
        </div>
        <label
          class="flex items-start gap-2 rounded-lg border border-outline-gray-2 px-3 py-2.5"
        >
          <input
            v-model="form.price_allowed"
            type="checkbox"
            class="mt-1"
            :disabled="!editable"
          />
          <span>
            <span class="block text-p-sm font-medium text-ink-gray-9">{{
              __("AI may give this price")
            }}</span>
            <span class="block text-p-xs text-ink-gray-6">{{
              __(
                "Off: the AI never states a price or amount from this item, and the safety filter removes any it writes. On: it may state the amounts written above, exactly."
              )
            }}</span>
          </span>
        </label>

        <!-- links and the file -->
        <div>
          <div class="mb-1.5 flex items-center gap-2">
            <span class="text-xs text-ink-gray-5">{{ __("Links") }}</span>
            <template v-if="editable">
              <Button
                size="sm"
                variant="ghost"
                icon-left="plus"
                :label="__('Add a link')"
                @click="addLink"
              />
              <Button
                size="sm"
                variant="ghost"
                icon-left="lucide-image"
                :label="__('Pick a published post')"
                @click="openPosts"
              />
            </template>
          </div>
          <p v-if="!form.links.length" class="text-p-sm text-ink-gray-5">
            {{ __("None: the AI gives no link for this item.") }}
          </p>
          <div
            v-for="(link, i) in form.links"
            :key="i"
            class="mb-2 flex flex-wrap items-center gap-2"
          >
            <FormControl
              v-model="link.link_type"
              type="select"
              class="w-40"
              :options="
                meta.link_types.map((t) => ({ label: __(t), value: t }))
              "
              :disabled="!editable"
              :aria-label="__('Link type')"
            />
            <TextInput
              v-model="link.url"
              class="min-w-0 flex-1"
              placeholder="https://"
              :disabled="!editable"
              :aria-label="__('URL')"
            />
            <span
              v-if="link.content_post"
              class="text-xs text-ink-gray-5"
              :title="__('From the content calendar')"
              >{{ link.content_post
              }}{{
                link.meta_post_id ? ` · Meta ${link.meta_post_id}` : ""
              }}</span
            >
            <Button
              v-if="editable"
              variant="ghost"
              icon="x"
              :aria-label="__('Remove')"
              @click="form.links.splice(i, 1)"
            />
          </div>
        </div>
        <div>
          <div class="mb-1.5 text-xs text-ink-gray-5">
            {{ __("File the AI may send") }}
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <a
              v-if="form.send_file"
              :href="form.send_file"
              target="_blank"
              class="truncate text-p-sm text-ink-gray-8 underline"
              >{{ fileName(form.send_file) }}</a
            >
            <span v-else class="text-p-sm text-ink-gray-5">{{
              __("None")
            }}</span>
            <template v-if="editable">
              <FileUploader
                :upload-args="{ private: false }"
                @success="setFile"
              >
                <template #default="{ openFileSelector, uploading }">
                  <Button
                    size="sm"
                    variant="subtle"
                    icon-left="lucide-paperclip"
                    :label="uploading ? __('Uploading…') : __('Upload')"
                    :disabled="uploading"
                    @click="openFileSelector()"
                  />
                </template>
              </FileUploader>
              <Button
                v-if="form.send_file"
                size="sm"
                variant="ghost"
                :label="__('Remove')"
                @click="form.send_file = null"
              />
            </template>
          </div>
          <p class="mt-1 text-p-xs text-ink-gray-5">
            {{
              __(
                "A public file, for example a brochure PDF: the AI may give its link."
              )
            }}
          </p>
        </div>

        <!-- kept current by -->
        <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <FormControl
            v-model="form.team"
            type="select"
            :label="__('Team that keeps it current')"
            :options="teamOptions"
            :disabled="!editable"
          />
          <FormControl
            v-model="form.review_on"
            type="date"
            :label="__('Review by')"
            :description="__('From this day it shows under Needs review.')"
            :disabled="!editable"
          />
        </div>
        <p v-if="saved?.modified_by" class="text-xs text-ink-gray-5">
          {{
            __(
              "Changed by {0}, {1}",
              saved.modified_by,
              timeAgo(saved.modified || "")
            )
          }}
        </p>
      </div>
    </div>

    <!-- posts the content calendar published -->
    <Dialog
      v-model="postsOpen"
      :options="{ title: __('Pick a published post'), size: 'xl' }"
    >
      <template #body-content>
        <div class="flex flex-col gap-3">
          <TextInput
            v-model="postSearch"
            type="search"
            :placeholder="__('Search posts')"
            :debounce="400"
          />
          <p v-if="postsError" class="text-p-sm text-ink-red-4">
            {{ postsError }}
          </p>
          <p v-else-if="!posts.length" class="text-p-sm text-ink-gray-5">
            {{
              __(
                "No post published on Facebook or Instagram through the content calendar matches."
              )
            }}
          </p>
          <button
            v-for="p in posts"
            :key="`${p.post}-${p.meta_post_id}`"
            type="button"
            class="flex flex-col rounded-lg border border-outline-gray-2 px-3 py-2 text-left hover:bg-surface-gray-2"
            @click="pickPost(p)"
          >
            <span class="truncate text-p-sm text-ink-gray-9">{{
              p.title || p.post
            }}</span>
            <span class="text-xs text-ink-gray-5"
              >{{ __(p.link_type) }} · {{ p.customer || p.post }}
              {{
                p.published_on
                  ? "· " + dayjs(p.published_on).format("D MMM YYYY")
                  : ""
              }}</span
            >
          </button>
        </div>
      </template>
    </Dialog>

    <Dialog
      v-model="confirmDelete"
      :options="{
        title: __('Delete this item?'),
        message: __(
          'It leaves search and the AI\'s replies at once. To keep it for later, set it to Draft instead.'
        ),
        actions: [
          {
            label: __('Delete'),
            variant: 'solid',
            theme: 'red',
            onClick: remove,
          },
        ],
      }"
    />
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { errorText, timeAgo } from "@/utils";
import {
  Badge,
  Button,
  Dialog,
  FileUploader,
  FormControl,
  TextInput,
  call,
  createListResource,
  dayjs,
  toast,
} from "frappe-ui";
import { computed, onMounted, ref, watch } from "vue";
import type { ContentPost, KnowledgeItem, KnowledgeMeta } from "./knowledge";

const API = "helpdesk.api.company_knowledge";

const props = defineProps<{ name: string; meta: KnowledgeMeta }>();
const emit = defineEmits<{
  (e: "saved", name: string): void;
  (e: "deleted"): void;
  (e: "back"): void;
}>();

const form = ref<KnowledgeItem | null>(null);
const saved = ref<KnowledgeItem | null>(null);
const initial = ref("");
const loading = ref(false);
const loadError = ref("");
const saving = ref(false);
const error = ref("");
const confirmDelete = ref(false);

const editable = computed(() =>
  props.name ? !!saved.value?.can_edit : props.meta.can_edit
);
const dirty = computed(
  () => !!form.value && JSON.stringify(form.value) !== initial.value
);

function blank(): KnowledgeItem {
  return {
    kind: props.meta.kinds[0] || "FAQ",
    title: "",
    status: "Draft",
    purposes: "All",
    price_allowed: false,
    valid_from: null,
    valid_to: null,
    text: "",
    send_file: null,
    team: "",
    review_on: null,
    links: [],
  };
}

function show(item: KnowledgeItem) {
  saved.value = item;
  const editing: KnowledgeItem = {
    kind: item.kind,
    title: item.title,
    status: item.status,
    purposes: item.purposes || "All",
    price_allowed: !!item.price_allowed,
    valid_from: item.valid_from,
    valid_to: item.valid_to,
    text: item.text || "",
    send_file: item.send_file,
    team: item.team || "",
    review_on: item.review_on,
    links: (item.links || []).map((l) => ({ ...l })),
  };
  form.value = editing;
  initial.value = JSON.stringify(editing);
}

async function load() {
  if (!props.name) {
    saved.value = null;
    form.value = blank();
    initial.value = JSON.stringify(form.value);
    return;
  }
  loading.value = true;
  try {
    show(
      (await call(`${API}.get_item`, { name: props.name })) as KnowledgeItem
    );
    loadError.value = "";
  } catch (err) {
    loadError.value = errorText(err, __("Not loaded"));
  } finally {
    loading.value = false;
  }
}

const searchLine = computed(() => {
  const item = saved.value;
  if (!item) return "";
  if (item.status !== "Published" || item.expired)
    return __("Not searched: only published, current items are.");
  if (!item.indexed_on) return __("Being added to search…");
  return props.meta.search_mode === "meaning"
    ? __("Found by meaning and keywords.")
    : __("Found by keywords.");
});

// purposes: All, or a few of the settings' names, kept as "Sales, Jobs"
const chosen = computed(() =>
  (form.value?.purposes || "")
    .split(",")
    .map((p) => p.trim())
    .filter(Boolean)
);
const isAll = computed(
  () => !chosen.value.length || chosen.value.includes("All")
);

function setAll() {
  if (form.value) form.value.purposes = "All";
}

function toggle(purpose: string) {
  if (!form.value) return;
  const now = isAll.value ? [] : [...chosen.value];
  const at = now.indexOf(purpose);
  if (at >= 0) now.splice(at, 1);
  else now.push(purpose);
  form.value.purposes = now.length
    ? props.meta.purposes.filter((p) => now.includes(p)).join(", ")
    : "All";
}

function addLink() {
  form.value?.links.push({
    link_type: props.meta.link_types[0] || "Web page",
    url: "",
    content_post: "",
  });
}

function setFile(file: { file_url: string }) {
  if (form.value) form.value.send_file = file.file_url;
}

function fileName(url: string) {
  return decodeURIComponent(url.split("/").pop() || url);
}

const teams = createListResource({
  doctype: "HD Team",
  fields: ["name"],
  filters: { disabled: 0 },
  pageLength: 999,
  auto: true,
});
const teamOptions = computed(() => [
  { label: __("None"), value: "" },
  ...((teams.data as { name: string }[] | null) || []).map((t) => ({
    label: t.name,
    value: t.name,
  })),
]);

async function save() {
  if (!form.value) return;
  saving.value = true;
  error.value = "";
  try {
    const item = (await call(`${API}.save_item`, {
      name: props.name || null,
      values: {
        ...form.value,
        team: form.value.team || null,
        modified: saved.value?.modified,
      },
    })) as KnowledgeItem;
    show(item);
    toast.success(__("Saved"));
    emit("saved", item.name as string);
  } catch (err) {
    error.value = errorText(err, __("Not saved"));
  } finally {
    saving.value = false;
  }
}

async function remove() {
  try {
    await call(`${API}.delete_item`, { name: props.name });
    confirmDelete.value = false;
    toast.success(__("Deleted"));
    emit("deleted");
  } catch (err) {
    toast.error(errorText(err, __("Not deleted")));
  }
}

// posts the content calendar published on Facebook or Instagram
const postsOpen = ref(false);
const postSearch = ref("");
const posts = ref<ContentPost[]>([]);
const postsError = ref("");

async function loadPosts() {
  try {
    posts.value = (await call(`${API}.content_posts`, {
      search: postSearch.value,
    })) as ContentPost[];
    postsError.value = "";
  } catch (err) {
    postsError.value = errorText(err, __("Not loaded"));
  }
}

function openPosts() {
  postsOpen.value = true;
  loadPosts();
}

function pickPost(post: ContentPost) {
  form.value?.links.push({
    link_type: post.link_type,
    url: post.url,
    content_post: post.post,
    meta_post_id: post.meta_post_id,
  });
  postsOpen.value = false;
}

watch(postSearch, loadPosts);
onMounted(load);
</script>
