<template>
  <div class="flex h-full flex-col">
    <ProjectNav :project-id="projectId">
      <template #actions>
        <Button
          size="md"
          :label="__('Refresh')"
          :loading="refreshing"
          :disabled="!data?.enabled"
          @click="refresh"
        >
          <template #icon
            ><LucideRefreshCw class="size-[18px]" aria-hidden="true"
          /></template>
        </Button>
      </template>
    </ProjectNav>

    <div class="relative flex-1 overflow-auto">
      <div
        class="mx-auto flex w-full max-w-3xl flex-col gap-4 px-4 pb-8 pt-4 md:px-8"
      >
        <TaskyState
          v-if="state.error && !data"
          class="rounded-xl border border-outline-gray-2 bg-surface-base py-14"
          error
          :icon="LucideCircleAlert"
          :title="__('Couldn\'t load the social channels')"
          :message="
            errorText(state.error, __('Check your connection and try again.'))
          "
        >
          <Button :label="__('Retry')" @click="state.reload()" />
        </TaskyState>

        <div
          v-else-if="!data"
          class="h-40 animate-pulse rounded-xl bg-surface-gray-3"
          aria-busy="true"
        />

        <template v-else>
          <div>
            <h2 class="mb-1 text-base font-semibold text-ink-gray-9">
              {{ __("Social channels") }}
            </h2>
            <p class="max-w-prose text-p-sm text-ink-gray-6">
              {{
                __(
                  "The client's LinkedIn, YouTube, Threads and other accounts, connected through Postiz, so approved posts go out from the content calendar. Facebook and Instagram are on the Meta tab."
                )
              }}
            </p>
          </div>

          <TaskyState
            v-if="!data.enabled"
            class="rounded-xl border border-outline-gray-2 bg-surface-base py-14"
            :icon="LucidePlugZap"
            :title="__('Postiz isn\'t set up yet')"
            :message="
              __(
                'A System Manager adds the Postiz key in Settings → Postiz, then you can connect this client.'
              )
            "
          />

          <template v-else>
            <!-- connect a new account -->
            <section
              class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
            >
              <h3 class="text-base font-semibold text-ink-gray-9">
                {{ __("Connect an account") }}
              </h3>
              <p class="text-p-sm text-ink-gray-7">
                {{
                  __(
                    "Get a sign-in link for the platform and send it to the client (or open it, if you have their login). It works for one hour. When they're done, press Refresh and tick their new channel."
                  )
                }}
              </p>
              <div class="flex flex-wrap items-end gap-2">
                <FormControl
                  v-model="platform"
                  type="select"
                  class="w-56"
                  :label="__('Platform')"
                  :options="
                    data.link_platforms.map((p) => ({ label: __(p), value: p }))
                  "
                />
                <Button
                  variant="solid"
                  :label="__('Get link')"
                  :loading="linking === platform"
                  @click="getLink(platform)"
                >
                  <template #prefix>
                    <LucideLink class="size-4" aria-hidden="true" />
                  </template>
                </Button>
              </div>
              <p class="text-p-sm text-ink-gray-6">
                {{
                  __(
                    "Bluesky signs in with a form, not a link: connect it in Postiz, then press Refresh."
                  )
                }}
              </p>
            </section>

            <!-- Postiz channels no project has claimed, after a Refresh -->
            <section
              v-if="free"
              class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
            >
              <h3 class="text-base font-semibold text-ink-gray-9">
                {{ __("New in Postiz") }}
              </h3>
              <p v-if="!free.length" class="text-p-sm text-ink-gray-6">
                {{
                  __(
                    "Nothing new. If the client has just connected, wait a moment and press Refresh again."
                  )
                }}
              </p>
              <template v-else>
                <p class="text-p-sm text-ink-gray-7">
                  {{
                    __(
                      "Tick only this client's channels. Each channel belongs to one project."
                    )
                  }}
                </p>
                <fieldset class="flex flex-col gap-1">
                  <legend class="sr-only">{{ __("Channels to add") }}</legend>
                  <label
                    v-for="c in free"
                    :key="c.id"
                    class="flex min-h-11 items-center gap-2 text-base text-ink-gray-8"
                  >
                    <input
                      v-model="picked"
                      type="checkbox"
                      :value="c.id"
                      class="size-4 text-brand"
                    />
                    <ChannelIcon
                      :channel="iconFor(c.platform)"
                      class="size-4 shrink-0"
                    />
                    <span class="min-w-0 truncate">{{ c.name }}</span>
                    <span class="text-p-sm text-ink-gray-6">
                      {{ __(c.platform) }}
                      <template v-if="c.profile">· {{ c.profile }}</template>
                    </span>
                  </label>
                </fieldset>
                <div class="flex justify-end">
                  <Button
                    variant="solid"
                    :label="__('Add to this project')"
                    :loading="adding"
                    :disabled="!picked.length"
                    @click="addPicked"
                  />
                </div>
              </template>
            </section>

            <TaskyState
              v-if="!data.channels.length"
              class="rounded-xl border border-outline-gray-2 bg-surface-base py-14"
              :icon="LucideRadioTower"
              :title="__('No channels yet')"
              :message="
                __(
                  'Connect an account above, then press Refresh to add it here.'
                )
              "
            />

            <!-- this project's channels -->
            <section
              v-for="c in data.channels"
              :key="c.name"
              class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
            >
              <div class="flex flex-wrap items-center gap-2">
                <ChannelIcon
                  :channel="iconFor(c.platform)"
                  class="size-5 shrink-0"
                />
                <span
                  class="min-w-0 truncate text-base font-semibold text-ink-gray-9"
                >
                  {{ c.display_name || __(c.platform) }}
                </span>
                <TaskyBadge
                  :tone="CHANNEL_STATUS[c.status].tone"
                  :icon="CHANNEL_STATUS[c.status].icon"
                  :label="__(CHANNEL_STATUS[c.status].label)"
                />
              </div>
              <dl
                class="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 text-p-sm"
              >
                <dt class="text-ink-gray-6">{{ __("Platform") }}</dt>
                <dd class="text-ink-gray-8">{{ __(c.platform) }}</dd>
                <template v-if="c.profile">
                  <dt class="text-ink-gray-6">{{ __("Profile") }}</dt>
                  <dd class="min-w-0 truncate text-ink-gray-8">
                    <a
                      v-if="c.profile_url"
                      :href="c.profile_url"
                      target="_blank"
                      rel="noopener"
                      class="rounded text-brand-ink underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                    >
                      {{ c.profile }}
                    </a>
                    <template v-else>{{ c.profile }}</template>
                  </dd>
                </template>
                <template v-if="c.connected_by">
                  <dt class="text-ink-gray-6">{{ __("Added by") }}</dt>
                  <dd class="text-ink-gray-8">
                    {{ c.connected_by }}
                    <template v-if="c.connected_on">
                      · {{ dateFormat(c.connected_on, "D MMM YYYY") }}
                    </template>
                  </dd>
                </template>
              </dl>

              <div
                v-if="c.platform === 'YouTube' || c.platform === 'TikTok'"
                class="grid grid-cols-1 gap-3 sm:grid-cols-2"
              >
                <template v-if="c.platform === 'YouTube'">
                  <FormControl
                    type="select"
                    :label="__('Default visibility')"
                    :model-value="c.defaults.visibility || 'public'"
                    :options="YOUTUBE_VISIBILITY"
                    @update:model-value="
                      (v: string) => saveDefault(c, 'visibility', v)
                    "
                  />
                  <FormControl
                    type="select"
                    :label="__('Made for kids')"
                    :model-value="c.defaults.made_for_kids || ''"
                    :options="[
                      { label: __('Ask each time'), value: '' },
                      ...MADE_FOR_KIDS,
                    ]"
                    @update:model-value="
                      (v: string) => saveDefault(c, 'made_for_kids', v)
                    "
                  />
                </template>
                <FormControl
                  v-else
                  type="select"
                  :label="__('Who can see videos')"
                  :model-value="c.defaults.privacy_level || ''"
                  :options="[
                    { label: __('Ask each time'), value: '' },
                    ...TIKTOK_PRIVACY,
                  ]"
                  @update:model-value="
                    (v: string) => saveDefault(c, 'privacy_level', v)
                  "
                />
              </div>

              <p v-if="c.last_error" role="alert" class="text-p-sm text-danger">
                {{ c.last_error }}
              </p>
              <div class="flex flex-wrap justify-end gap-2">
                <Button
                  v-if="
                    c.status !== 'Connected' &&
                    data.link_platforms.includes(c.platform)
                  "
                  variant="solid"
                  :label="__('Reconnect')"
                  :loading="linking === c.platform"
                  @click="getLink(c.platform)"
                />
                <Button
                  theme="red"
                  :label="__('Remove')"
                  @click="removing = c"
                />
              </div>
            </section>
          </template>
        </template>
      </div>
    </div>

    <Dialog
      v-model="linkOpen"
      :options="{
        title: __('Sign-in link for {0}', __(link.platform)),
        size: 'md',
      }"
    >
      <template #body-content>
        <div class="flex flex-col gap-3">
          <p class="text-p-sm text-ink-gray-7">
            {{
              __(
                "Send this to the client. It works for one hour and needs no Postiz login. When they're done, press Refresh."
              )
            }}
          </p>
          <code
            :aria-label="__('Sign-in link')"
            class="break-all rounded border border-outline-gray-2 bg-surface-gray-1 px-2 py-1.5 font-mono text-sm text-ink-gray-8"
          >
            {{ link.url }}
          </code>
        </div>
      </template>
      <template #actions>
        <div class="flex flex-wrap justify-end gap-2">
          <Button
            :label="__('Copy')"
            @click="copyToClipboard(link.url, __('Link copied'))"
          >
            <template #prefix>
              <LucideCopy class="size-4" aria-hidden="true" />
            </template>
          </Button>
          <Button variant="solid" :label="__('Open')" :link="link.url">
            <template #prefix>
              <LucideExternalLink class="size-4" aria-hidden="true" />
            </template>
          </Button>
        </div>
      </template>
    </Dialog>

    <Dialog
      :model-value="!!removing"
      :options="{ title: __('Remove this channel?'), size: 'sm' }"
      @update:model-value="(v: boolean) => !v && (removing = null)"
    >
      <template #body-content>
        <p class="text-p-sm text-ink-gray-7">
          {{
            __(
              "The hub stops posting to {0}. The account stays connected in Postiz; an admin removes it there.",
              removing?.display_name || __(removing?.platform || "")
            )
          }}
        </p>
      </template>
      <template #actions>
        <div class="flex justify-end gap-2">
          <Button :label="__('Keep it')" @click="removing = null" />
          <Button
            theme="red"
            variant="solid"
            :label="__('Remove channel')"
            :loading="removeBusy"
            @click="remove"
          />
        </div>
      </template>
    </Dialog>
  </div>
</template>

<script setup lang="ts">
import TaskyBadge from "@/components/TaskyBadge.vue";
import TaskyState from "@/components/TaskyState.vue";
import ChannelIcon from "@/pages/content/components/ChannelIcon.vue";
import { __ } from "@/translation";
import { copyToClipboard, dateFormat, errorText } from "@/utils";
import {
  Button,
  call,
  createResource,
  Dialog,
  FormControl,
  toast,
} from "frappe-ui";
import { computed, reactive, ref } from "vue";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideCopy from "~icons/lucide/copy";
import LucideExternalLink from "~icons/lucide/external-link";
import LucideLink from "~icons/lucide/link";
import LucidePlugZap from "~icons/lucide/plug-zap";
import LucideRadioTower from "~icons/lucide/radio-tower";
import LucideRefreshCw from "~icons/lucide/refresh-cw";
import ProjectNav from "./components/ProjectNav.vue";
import {
  CHANNEL_STATUS,
  iconFor,
  MADE_FOR_KIDS,
  type PostizChannel,
  TIKTOK_PRIVACY,
  YOUTUBE_VISIBILITY,
} from "./postizMeta";

interface FreeChannel {
  id: string;
  platform: string;
  name?: string | null;
  profile?: string | null;
}
interface ChannelsData {
  enabled: boolean;
  channels: PostizChannel[];
  link_platforms: string[];
}

const props = defineProps<{ projectId: string }>();

const state = createResource({
  url: "helpdesk.api.postiz.get_channels",
  makeParams: () => ({ project: props.projectId }),
  auto: true,
});
const data = computed(() => state.data as ChannelsData | undefined);

const platform = ref("LinkedIn");
const linking = ref<string | null>(null);
const linkOpen = ref(false);
const link = reactive({ platform: "", url: "" });

async function getLink(which: string) {
  linking.value = which;
  try {
    const { url } = await call("helpdesk.api.postiz.connect_link", {
      project: props.projectId,
      platform: which,
    });
    link.platform = which;
    link.url = url;
    linkOpen.value = true;
  } catch (e) {
    toast.error(errorText(e, __("Couldn't get a sign-in link.")));
  } finally {
    linking.value = null;
  }
}

// null until a Refresh has asked Postiz
const free = ref<FreeChannel[] | null>(null);
const picked = ref<string[]>([]);
const refreshing = ref(false);

async function refresh() {
  refreshing.value = true;
  try {
    const answer = await call("helpdesk.api.postiz.refresh_channels", {
      project: props.projectId,
    });
    state.setData({ ...data.value, channels: answer.channels });
    free.value = answer.free;
    picked.value = [];
  } catch (e) {
    toast.error(errorText(e, __("Couldn't reach Postiz. Try again.")));
  } finally {
    refreshing.value = false;
  }
}

const adding = ref(false);
async function addPicked() {
  adding.value = true;
  try {
    await call("helpdesk.api.postiz.add_channels", {
      project: props.projectId,
      integration_ids: picked.value,
    });
    free.value = (free.value || []).filter((c) => !picked.value.includes(c.id));
    picked.value = [];
    await state.reload();
    toast.success(__("Channels added"));
  } catch (e) {
    toast.error(errorText(e, __("Couldn't add those channels.")));
  } finally {
    adding.value = false;
  }
}

async function saveDefault(
  channel: PostizChannel,
  key: "visibility" | "made_for_kids" | "privacy_level",
  value: string
) {
  try {
    const saved: PostizChannel = await call(
      "helpdesk.api.postiz.set_channel_defaults",
      { channel: channel.name, defaults: { ...channel.defaults, [key]: value } }
    );
    channel.defaults = saved.defaults;
    toast.success(__("Saved"));
  } catch (e) {
    toast.error(errorText(e, __("Couldn't save that.")));
  }
}

const removing = ref<PostizChannel | null>(null);
const removeBusy = ref(false);
async function remove() {
  if (!removing.value) return;
  removeBusy.value = true;
  try {
    const channels = await call("helpdesk.api.postiz.remove_channel", {
      channel: removing.value.name,
    });
    state.setData({ ...data.value, channels });
    removing.value = null;
    toast.success(__("Channel removed"));
  } catch (e) {
    toast.error(errorText(e, __("Couldn't remove the channel.")));
  } finally {
    removeBusy.value = false;
  }
}
</script>
