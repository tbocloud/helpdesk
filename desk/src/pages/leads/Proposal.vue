<template>
  <div class="flex h-full flex-col">
    <LayoutHeader>
      <template #left-header>
        <Button
          class="mr-2 shrink-0"
          variant="ghost"
          :label="__('Back')"
          :tooltip="__('Back')"
          @click="goBack"
        >
          <template #icon>
            <LucideArrowLeft class="size-4" aria-hidden="true" />
          </template>
        </Button>
        <nav
          class="flex min-w-0 items-center gap-1.5 text-lg-medium"
          :aria-label="__('Breadcrumb')"
        >
          <router-link
            :to="{ name: 'Leads' }"
            class="hidden shrink-0 rounded text-ink-gray-6 hover:text-ink-gray-8 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-4 sm:inline"
            >{{ __("Leads") }}</router-link
          >
          <LucideChevronRight
            class="hidden size-4 shrink-0 text-ink-gray-4 sm:inline"
            aria-hidden="true"
          />
          <router-link
            :to="{ name: 'Lead', params: { leadId } }"
            class="min-w-0 shrink truncate rounded text-ink-gray-6 hover:text-ink-gray-8 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-4"
            >{{ proposal?.lead_name || leadId }}</router-link
          >
          <LucideChevronRight
            class="hidden size-4 shrink-0 text-ink-gray-4 sm:inline"
            aria-hidden="true"
          />
          <h1 class="sr-only truncate text-ink-gray-9 sm:not-sr-only">
            {{ proposal?.title || proposalId }}
          </h1>
        </nav>
      </template>
      <template v-if="proposal" #right-header>
        <TaskyBadge
          class="hidden sm:inline-flex"
          :label="statusLabel"
          :tone="proposalTone(proposal.status)"
        />
        <Button
          v-if="isDraft && proposal.can_write"
          size="md"
          variant="ghost"
          :label="__('Delete draft')"
          :tooltip="__('Delete draft')"
          :loading="deleteResource.loading"
          @click="askDelete"
        >
          <template #icon>
            <LucideTrash2 class="size-4" aria-hidden="true" />
          </template>
        </Button>
        <Dropdown :options="shareOptions">
          <Button size="md" :label="__('Share')">
            <template #prefix>
              <LucideShare2 class="size-4" aria-hidden="true" />
            </template>
          </Button>
        </Dropdown>
        <Button
          v-if="editable"
          size="md"
          :label="dirty ? __('Save changes') : __('Saved')"
          :disabled="!dirty"
          :loading="saveResource.loading"
          @click="save"
        />
        <Button
          v-else-if="isDraft && proposal.can_write"
          size="md"
          :label="__('Reopen')"
          :tooltip="__('Change it again; mark it ready before sending')"
          :loading="readyResource.loading"
          @click="markReady(false)"
        />
        <Button
          v-else-if="proposal.can_write && proposal.is_latest"
          size="md"
          :label="isMobileView ? __('Revise') : __('Create revision')"
          :loading="revisionResource.loading"
          @click="revisionResource.submit({ name: proposalId })"
        />
        <!-- a draft is marked ready (its numbers fixed) before it goes out; Send does both -->
        <Button
          v-if="editable && canSendStatus"
          size="md"
          :label="__('Mark ready')"
          :disabled="!!proposal.share_blockers.length || dirty"
          :tooltip="readyTooltip"
          :loading="readyResource.loading"
          @click="markReady(true)"
        >
          <template #prefix>
            <LucideCircleCheck class="size-4" aria-hidden="true" />
          </template>
        </Button>
        <!-- the client said yes outside the page (email, a call, a signed copy) -->
        <Button
          v-if="proposal.can_mark_accepted"
          size="md"
          :label="__('Mark accepted')"
          :tooltip="
            __('The client accepted by email, on a call or on a signed copy')
          "
          @click="showAccept = true"
        >
          <!-- its icon only on a phone (the label stays its accessible name) -->
          <template #[iconSlot]>
            <LucideCircleCheck class="size-4" aria-hidden="true" />
          </template>
        </Button>
        <Button
          v-if="proposal.can_write && canSendStatus"
          variant="solid"
          size="md"
          :label="proposal.status === 'Draft' ? __('Send') : __('Send again')"
          :disabled="
            !!(editable ? proposal.share_blockers : proposal.send_blockers)
              .length || dirty
          "
          :tooltip="sendTooltip"
          @click="openSend"
        >
          <template #prefix>
            <LucideSend class="size-4" aria-hidden="true" />
          </template>
        </Button>
      </template>
    </LayoutHeader>

    <div ref="scroller" class="relative flex-1 overflow-auto">
      <div class="flex w-full flex-col gap-4 px-4 pb-8 pt-4 md:px-8">
        <TaskyState
          v-if="detail.error && !proposal"
          class="rounded-xl border border-outline-gray-2 bg-surface-base py-14"
          error
          :icon="LucideCircleAlert"
          :title="__('Couldn\'t load the document')"
          :message="
            errorText(detail.error, __('Check your connection and try again.'))
          "
        >
          <Button :label="__('Try again')" @click="detail.reload()" />
          <Button
            :label="__('Back to the lead')"
            :route="{ name: 'Lead', params: { leadId } }"
          />
        </TaskyState>

        <div
          v-else-if="!proposal"
          class="grid grid-cols-1 gap-5 xl:grid-cols-2"
          aria-busy="true"
          :aria-label="__('Loading')"
        >
          <div class="h-96 animate-pulse rounded-xl bg-surface-gray-3" />
          <div class="h-96 animate-pulse rounded-xl bg-surface-gray-3" />
        </div>

        <div v-else class="grid grid-cols-1 gap-5 xl:grid-cols-2">
          <div class="flex min-w-0 flex-col gap-5">
            <!-- a revision made because the client asked for changes: what they asked -->
            <div
              v-if="proposal.changes_asked"
              role="status"
              class="flex items-start gap-2 rounded-lg bg-info-soft px-3 py-2 text-p-sm text-info"
            >
              <LucideMessageSquareText
                class="mt-0.5 size-4 shrink-0"
                aria-hidden="true"
              />
              <div class="flex min-w-0 flex-col gap-1">
                <span class="font-medium">{{
                  __(
                    "Changes asked by {0} on {1}",
                    proposal.changes_asked.by || __("the client"),
                    shortDate(proposal.changes_asked.on)
                  )
                }}</span>
                <span class="break-words text-ink-gray-8">{{
                  proposal.changes_asked.reason ||
                  __("No reason given. Ask the client what to change.")
                }}</span>
              </div>
            </div>
            <!-- why Send is off, in the ERP site's words -->
            <div
              v-if="
                proposal.can_write &&
                canSendStatus &&
                proposal.send_blockers.length
              "
              role="status"
              class="flex items-start gap-2 rounded-xl bg-warning-soft px-4 py-3 text-p-sm text-warning"
            >
              <LucideTriangleAlert
                class="mt-0.5 size-4 shrink-0"
                aria-hidden="true"
              />
              <div class="flex flex-col gap-1">
                <span class="font-medium">{{ __("Can't send yet") }}</span>
                <span v-for="(reason, i) in proposal.send_blockers" :key="i">{{
                  reason
                }}</span>
                <!-- the commonest reason, fixed from here: the same dialog as the Investment's -->
                <div
                  v-if="editable && proposal.can_price && !proposal.quotation"
                  class="mt-1"
                >
                  <Button
                    :label="__('Price the proposal')"
                    @click="showPricing = true"
                  />
                </div>
              </div>
            </div>
            <p
              v-if="isDraft && proposal.ready_on"
              role="status"
              class="flex items-start gap-2 rounded-xl bg-success-soft px-4 py-3 text-p-sm text-success"
            >
              <LucideCircleCheck
                class="mt-0.5 size-4 shrink-0"
                aria-hidden="true"
              />
              {{
                __(
                  "Ready to send. The content and the numbers are fixed; Reopen to change them."
                )
              }}
            </p>
            <p
              v-if="!isDraft"
              class="rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-3 text-p-sm text-ink-gray-7"
            >
              {{
                proposal.is_latest
                  ? __(
                      "This version went to the client and can't change. Create a revision to edit it; the client keeps this one until you send the new one."
                    )
                  : __("A newer version of this document exists.")
              }}
            </p>

            <ProposalTracking :proposal="proposal" />

            <section
              class="flex flex-col gap-4 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
              :aria-label="__('Details')"
            >
              <FormControl
                v-model="form.title"
                :label="__('Title')"
                maxlength="140"
                :disabled="!editable"
              />
              <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <FormControl
                  v-model="form.valid_till"
                  type="date"
                  :label="__('Valid till')"
                  :disabled="!editable"
                />
                <FormControl
                  v-if="proposal.dated"
                  v-model="form.start_date"
                  type="date"
                  :label="__('Project start date')"
                  :description="
                    __(
                      'The dated sections take their dates from it when you save.'
                    )
                  "
                  :disabled="!editable"
                />
              </div>
              <FormControl
                v-if="letterHeadOptions.length > 1"
                v-model="form.letter_head"
                type="select"
                :label="__('Letter head')"
                :options="letterHeadOptions"
                :disabled="!editable"
              />
              <p
                v-else-if="options?.enabled && options?.can_edit_templates"
                role="status"
                class="flex items-start gap-2 rounded-xl bg-warning-soft px-3.5 py-2.5 text-p-sm text-warning"
              >
                <LucideTriangleAlert
                  class="mt-0.5 size-4 shrink-0"
                  aria-hidden="true"
                />
                {{
                  __(
                    "The ERP site has no Letter Head yet, so proposals show only the company's logo. Add one there (Letter Head) and mark it default."
                  )
                }}
              </p>
              <p v-if="isProposal" class="text-p-sm text-ink-gray-7">
                {{
                  __(
                    "Template: {0}",
                    template?.template_name || proposal.template || __("none")
                  )
                }}
              </p>
              <p class="text-p-sm tabular-nums text-ink-gray-6">
                {{ __("About {0} pages", String(pages)) }}
                <template v-if="isProposal && proposal.page_guide">
                  · {{ __("guide: {0}", proposal.page_guide) }}</template
                >
              </p>
              <p
                v-if="proposal.ai && (isProposal || kind?.ai_sections.length)"
                class="text-p-sm tabular-nums text-ink-gray-6"
              >
                {{
                  __(
                    "AI on this document: {0} runs, {1} tokens, about ${2}",
                    String(proposal.ai.runs),
                    (
                      proposal.ai.input_tokens + proposal.ai.output_tokens
                    ).toLocaleString(),
                    proposal.ai.cost_usd.toFixed(3)
                  )
                }}
                <template v-if="proposal.ai.estimate_tokens">
                  ·
                  {{
                    __(
                      "a full regenerate is about {0} tokens",
                      proposal.ai.estimate_tokens.toLocaleString()
                    )
                  }}</template
                >
              </p>
            </section>

            <DocumentQuestionnaire
              v-if="proposal.questionnaire"
              :proposal="proposalId"
              :questionnaire="proposal.questionnaire"
              :section-types="kind?.section_types || []"
              :can-write="proposal.can_write"
              :editable="editable"
              :dirty="dirty"
              :lead-email="proposal.lead_email"
              @changed="takePricing"
            />

            <ProposalAssistant
              v-if="isProposal"
              :proposal="proposalId"
              :chat="proposal.chat || []"
              :ai="!!options?.ai"
              :editable="editable"
              :dirty="dirty"
              @changed="setProposal"
            />

            <details
              v-if="isProposal"
              class="rounded-xl border border-outline-gray-2 bg-surface-base"
            >
              <summary
                class="flex min-h-[56px] cursor-pointer items-center rounded-xl px-4 text-base font-semibold text-ink-gray-9"
              >
                {{ __("Client, requirements and scoping") }}
              </summary>
              <div
                class="flex flex-col gap-5 border-t border-outline-gray-2 p-5"
              >
                <ClientProfileForm
                  v-model="form.client_profile"
                  :lead="leadId"
                  :can-read="!!options?.ai"
                  :disabled="!editable"
                />
                <FormControl
                  v-model="form.requirements"
                  type="textarea"
                  :rows="4"
                  :label="__('Customer requirements')"
                  maxlength="8000"
                  :disabled="!editable"
                />
                <ProposalScopingForm
                  v-model="form.scoping"
                  :questions="template?.questions"
                  :catalogue="options?.catalogue || []"
                  :solution-type="proposal.solution_type"
                  :hosting="options?.hosting || []"
                  :branch-rate="branchRate"
                  :disabled="!editable"
                />
                <div class="grid grid-cols-1 gap-3 sm:grid-cols-3">
                  <ProposalTimelineField
                    :template="form.scoping.timeline_template"
                    :days="form.scoping.timeline_days || 0"
                    :timelines="options?.timelines || []"
                    :disabled="!editable"
                    @update="Object.assign(form.scoping, $event)"
                  />
                  <ProposalPaymentTermsField
                    :terms="form.scoping.payment_terms"
                    :milestones="form.scoping.payment_milestones || []"
                    :templates="options?.payment_terms || []"
                    :disabled="!editable"
                    @update="Object.assign(form.scoping, $event)"
                  />
                  <FormControl
                    :model-value="form.scoping.amc_plan || ''"
                    type="select"
                    :label="__('AMC plan to recommend')"
                    :options="amcOptions"
                    :disabled="!editable"
                    @update:model-value="form.scoping.amc_plan = $event || null"
                  />
                </div>
                <div v-if="editable" class="flex flex-wrap items-center gap-3">
                  <Button
                    :label="__('Regenerate proposal')"
                    :disabled="dirty"
                    :tooltip="dirty ? __('Save your changes first') : ''"
                    :loading="regenerateAll.loading"
                    @click="regenerateProposal(false)"
                  >
                    <template #prefix>
                      <LucideRefreshCw class="size-4" aria-hidden="true" />
                    </template>
                  </Button>
                  <span class="text-p-sm text-ink-gray-6">{{
                    __(
                      "Rebuilds every section from the scoping and the libraries (and the narrative with AI). Sections you edited are kept."
                    )
                  }}</span>
                </div>
              </div>
            </details>

            <!-- the same Price card as the first page; Save reprices the quotation from it -->
            <section
              v-if="isProposal"
              class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
              :aria-labelledby="priceTitleId"
            >
              <h2
                :id="priceTitleId"
                class="text-base font-semibold text-ink-gray-9"
              >
                {{ __("Price") }}
              </h2>
              <!-- a site before proposals without price sends no with_price -->
              <template v-if="proposal.with_price !== undefined">
                <TabButtons
                  v-if="editable"
                  :model-value="form.with_price ? 'with' : 'without'"
                  :aria-label="__('Show the price')"
                  :options="priceOptions"
                  class="w-fit"
                  @update:model-value="form.with_price = $event === 'with'"
                />
                <p v-else class="text-p-sm text-ink-gray-7">
                  {{ form.with_price ? __("With price") : __("Without price") }}
                </p>
                <p v-if="!form.with_price" class="text-p-sm text-ink-gray-6">
                  {{
                    __(
                      "The client reads “Commercials shared separately”. Once they accept, a quotation priced from these prices is made for them to accept."
                    )
                  }}
                </p>
              </template>
              <fieldset :disabled="!editable" class="min-w-0">
                <ProposalPriceEstimate
                  v-model:scoping="form.scoping"
                  v-model:prices="modulePrices"
                  :catalogue="priceCatalogue"
                  :main-label="mainAppLabel(proposal.solution_type)"
                  :services="
                    implementationOf(proposal.solution_type) === 'Digital'
                  "
                  :home-currency="options?.currency || 'INR'"
                  :currencies="options?.currencies"
                  :branch-rate="branchRate"
                  :day-rate="dayRate"
                  :tax-templates="options?.tax_templates"
                  :tax="taxChoice"
                  :tax-lines="taxLines"
                  :discount="discount"
                  @currency="setCurrency"
                  @update:tax="form.tax = $event"
                />
              </fieldset>
            </section>

            <ProposalBlocks
              v-model:sections="form.sections"
              :proposal="proposalId"
              :editable="editable"
              :guidance="guidance"
              :section-types="
                kind?.section_types || options?.section_types || []
              "
              :busy="regenerating"
              @regenerate="regenerateSection($event, false)"
              @active="showInPreview"
            >
              <template #pricing>
                <ProposalPricingSummary
                  :proposal="proposal"
                  :price="livePrice"
                  :editable="editable && proposal.can_price"
                  @price="showPricing = true"
                  @changed="takePricing"
                />
              </template>
              <template #amc="{ body, setBody }">
                <ProposalAmcFees
                  :body="body"
                  :base="amcPrice.base"
                  :tax-rate="amcPrice.taxRate"
                  :currency="amcPrice.currency"
                  :editable="editable"
                  @update:body="setBody"
                />
                <ProposalAmcPoints
                  :body="body"
                  :editable="editable"
                  @update:body="setBody"
                />
              </template>
            </ProposalBlocks>

            <section
              v-if="proposal.revisions.length > 1"
              class="overflow-hidden rounded-xl border border-outline-gray-2 bg-surface-base"
              :aria-label="__('Versions')"
            >
              <h2
                class="border-b border-outline-gray-2 px-4 py-3 text-base font-semibold text-ink-gray-9"
              >
                {{ __("Versions") }}
              </h2>
              <ul role="list">
                <li
                  v-for="r in proposal.revisions"
                  :key="r.name"
                  class="border-b border-outline-gray-1 last:border-b-0"
                >
                  <router-link
                    :to="{
                      name: 'LeadProposal',
                      params: { leadId, proposalId: r.name },
                    }"
                    :aria-current="r.name === proposalId ? 'page' : undefined"
                    class="flex items-center gap-3 px-5 py-3.5 hover:bg-surface-gray-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-highlight"
                    :class="r.name === proposalId ? 'bg-brand-soft' : ''"
                  >
                    <span class="text-base text-ink-gray-8 tabular-nums">{{
                      __("Version {0}", String(r.revision_no + 1))
                    }}</span>
                    <span class="font-mono text-xs text-ink-gray-5">{{
                      r.name
                    }}</span>
                    <TaskyBadge
                      class="ml-auto"
                      :label="__(r.status)"
                      :tone="proposalTone(r.status)"
                    />
                  </router-link>
                </li>
              </ul>
            </section>
          </div>

          <div class="min-w-0">
            <!-- on a wide screen the preview scrolls on its own, beside the editor -->
            <div
              class="xl:sticky xl:top-0 xl:flex xl:flex-col"
              :style="
                wide && scrollerHeight
                  ? { maxHeight: `${scrollerHeight}px` }
                  : undefined
              "
            >
              <h2 class="mb-2 text-[13px] font-medium text-ink-gray-6">
                {{ __("What the client sees") }}
              </h2>
              <div
                ref="previewBox"
                class="min-h-0 xl:overflow-y-auto xl:overscroll-contain xl:rounded-xl"
              >
                <ProposalPreview
                  :title="form.title"
                  :client="proposal.client"
                  :solution-type="proposal.solution_type"
                  :kicker="isProposal ? null : proposal.kicker"
                  :contents="proposal.document_type !== 'Quotation'"
                  :parts="isProposal"
                  :headings="kind?.default_headings"
                  :valid-till="form.valid_till"
                  :sections="form.sections"
                  :quotation="form.with_price ? livePrice : null"
                  :without-price="isProposal && !form.with_price"
                  :pricing-mode="proposal.pricing_mode || 'Itemised'"
                  :modules="form.modules"
                  :letter-head="letterHeadPreview"
                  :amc-plan="form.scoping.amc_plan"
                  :active="activeSection"
                />
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <ProposalPricingDialog
      v-if="proposal"
      v-model:open="showPricing"
      :proposal="proposalId"
      @saved="onPriced"
    />

    <Dialog v-model:open="showSend" :title="__('Send to the client')" size="md">
      <form
        :id="sendFormId"
        class="flex flex-col gap-4"
        novalidate
        @submit.prevent="send"
      >
        <FormControl
          v-model="sendForm.recipients"
          type="email"
          :label="__('To')"
          :placeholder="__('client@example.com')"
          :description="
            __(
              'Type one or more addresses, separated by commas. The client gets an email with the link, from the ERP site.'
            )
          "
          required
        />
        <FormControl
          v-model="sendForm.cc"
          type="email"
          :label="__('Cc')"
          :placeholder="__('accounts@client.example')"
          :description="
            __(
              'Optional. People who get a copy, such as the client\'s accounts team or your manager. Separate addresses with commas.'
            )
          "
        />
        <p
          v-if="editable"
          class="rounded-lg bg-surface-gray-2 px-3 py-2 text-p-sm text-ink-gray-7"
        >
          {{
            __(
              "Sending marks it ready first: the content and the numbers are fixed. Create a revision to change it after."
            )
          }}
        </p>
        <FormControl
          v-if="options?.email_subject"
          v-model="sendForm.subject"
          type="text"
          maxlength="140"
          :label="__('Subject')"
          :placeholder="__('Blank: the standard subject')"
        />
        <FormControl
          v-model="sendForm.message"
          type="textarea"
          :rows="isTemplated ? 8 : 5"
          :label="__('Message')"
          :placeholder="
            __('A short note above the link. Blank: a standard greeting.')
          "
        />
        <p
          v-if="emailTemplate"
          class="flex flex-wrap items-center gap-x-1 text-p-sm text-ink-gray-6"
        >
          {{
            isTemplated
              ? __("Filled in from your team's email template.")
              : __("Your team has no email template yet.")
          }}
          <!-- Settings opens from the desktop sidebar only -->
          <button
            v-if="!isMobileView"
            type="button"
            class="rounded text-brand-ink underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
            @click="editEmailTemplate"
          >
            {{ isTemplated ? __("Edit the template") : __("Write one") }}
          </button>
        </p>
        <FormControl
          v-model="sendForm.attach_pdf"
          type="checkbox"
          :label="__('Attach the PDF too')"
        />
        <p v-if="sendError" role="alert" class="text-p-sm text-danger">
          {{ sendError }}
        </p>
      </form>
      <template #actions="{ close }">
        <div class="flex justify-end gap-2">
          <Button :label="__('Cancel')" @click="close" />
          <Button
            variant="solid"
            type="submit"
            :form="sendFormId"
            :label="__('Send')"
            :loading="sendResource.loading"
            :disabled="!sendForm.recipients.trim()"
          />
        </div>
      </template>
    </Dialog>

    <ProposalAcceptedDialog
      v-model:open="showAccept"
      :lead-id="leadId"
      @saved="detail.reload()"
    />

    <!-- one confirm for the actions that can't be undone or write over edits -->
    <Dialog v-model:open="confirm.open" :title="confirm.title" size="md">
      <p class="text-p-base text-ink-gray-7">{{ confirm.message }}</p>
      <template #actions="{ close }">
        <div class="flex justify-end gap-2">
          <Button :label="__('Cancel')" @click="close" />
          <Button
            variant="solid"
            :theme="confirm.danger ? 'red' : 'gray'"
            :label="confirm.action"
            @click="runConfirmed"
          />
        </div>
      </template>
    </Dialog>
  </div>
</template>

<script setup lang="ts">
import { shortDate } from "@/pages/tasky/taskMeta";
import {
  setActiveSettingsTab,
  showSettingsModal,
} from "@/components/Settings/settingsModal";
import { useAuthStore } from "@/stores/auth";
import LayoutHeader from "@/components/LayoutHeader.vue";
import { useOwnBackButton } from "@/composables/goBack";
import { useScreenSize } from "@/composables/screen";
import TaskyBadge from "@/components/TaskyBadge.vue";
import TaskyState from "@/components/TaskyState.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import {
  Button,
  call,
  createResource,
  Dialog,
  Dropdown,
  FormControl,
  TabButtons,
  toast,
} from "frappe-ui";
import { useElementSize } from "@vueuse/core";
import { computed, nextTick, reactive, ref, useId, watch } from "vue";
import { useRouter } from "vue-router";
import LucideArrowLeft from "~icons/lucide/arrow-left";
import LucideChevronRight from "~icons/lucide/chevron-right";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideMessageSquareText from "~icons/lucide/message-square-text";
import LucideRefreshCw from "~icons/lucide/refresh-cw";
import LucideSend from "~icons/lucide/send";
import LucideShare2 from "~icons/lucide/share-2";
import LucideTrash2 from "~icons/lucide/trash-2";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";
import { repriceAmc } from "./amcFees";
import ClientProfileForm from "./ClientProfileForm.vue";
import DocumentQuestionnaire from "./DocumentQuestionnaire.vue";
import { priced, priceLines, taxRows, type LivePrice } from "./livePrice";
import ProposalAcceptedDialog from "./ProposalAcceptedDialog.vue";
import ProposalAssistant from "./ProposalAssistant.vue";
import ProposalAmcFees from "./ProposalAmcFees.vue";
import ProposalAmcPoints from "./ProposalAmcPoints.vue";
import ProposalBlocks from "./ProposalBlocks.vue";
import ProposalPaymentTermsField from "./ProposalPaymentTermsField.vue";
import ProposalPriceEstimate from "./ProposalPriceEstimate.vue";
import ProposalPreview from "./ProposalPreview.vue";
import ProposalPricingDialog from "./ProposalPricingDialog.vue";
import ProposalPricingSummary from "./ProposalPricingSummary.vue";
import ProposalScopingForm from "./ProposalScopingForm.vue";
import ProposalTimelineField from "./ProposalTimelineField.vue";
import ProposalTracking from "./ProposalTracking.vue";
import {
  convertModules,
  documentType,
  emptyProfile,
  emptyScoping,
  estimatePages,
  fillEmailTemplate,
  implementationOf,
  inCurrency,
  listPrice,
  mainAppLabel,
  loadProposalOptions,
  proposalOptions,
  proposalTone,
  times,
  warnDropped,
  withCurrency,
  type CatalogueModule,
  type ClientProfile,
  type CurrencyChange,
  type Proposal,
  type ProposalModule,
  type ProposalOptions,
  type ProposalSection,
  type Scoping,
} from "./proposals";

const props = defineProps<{ leadId: string; proposalId: string }>();
const router = useRouter();
useOwnBackButton();
const { size: screen, isMobileView } = useScreenSize();
const sendFormId = `proposal-send-${useId()}`;
const priceTitleId = `proposal-price-${useId()}`;

loadProposalOptions();
const options = computed(
  () => proposalOptions.data as ProposalOptions | undefined
);

const proposal = ref<Proposal>();
const form = reactive({
  title: "",
  /** "": the default letter head */
  letter_head: "",
  valid_till: "" as string | null,
  start_date: "" as string | null,
  requirements: "",
  client_profile: emptyProfile() as ClientProfile,
  scoping: emptyScoping() as Scoping,
  modules: [] as ProposalModule[],
  sections: [] as ProposalSection[],
  /** false: the proposal goes without its price (TBO Smart's client-documents.md §1.2) */
  with_price: true,
  /** the price's tax template, "" for no tax; null: as the quotation has it, or its default */
  tax: null as string | null,
});
const saved = ref("");
const savedPriceKey = ref("");
const priceOptions = [
  { label: __("With price"), value: "with" },
  { label: __("Without price"), value: "without" },
];

function setCurrency(to: CurrencyChange) {
  form.scoping = withCurrency(form.scoping, to);
  form.modules = convertModules(form.modules, to.factor);
}
const branchRate = computed(() =>
  inCurrency(options.value?.branch_rate || 0, form.scoping)
);
const dayRate = computed(() =>
  inCurrency(options.value?.day_rate || 0, form.scoping)
);

/** A module's list price in the catalogue, in the proposal's currency. */
function catalogueRate(name: string) {
  return inCurrency(
    listPrice(options.value?.catalogue ?? [], name),
    form.scoping
  );
}

/** The catalogue with each module's price as the proposal has it (an Item's rate, say). */
const priceCatalogue = computed(
  () =>
    form.modules.map((m) => ({
      ...options.value?.catalogue?.find((c) => c.module_name === m.module_name),
      module_name: m.module_name,
      default_price: m.rate_overridden
        ? catalogueRate(m.module_name)
        : m.rate || 0,
    })) as CatalogueModule[]
);

/** The module prices set by hand, by name; the Price card writes them back onto the modules. */
const modulePrices = computed({
  get: () =>
    Object.fromEntries(
      form.modules
        .filter((m) => m.rate_overridden)
        .map((m) => [m.module_name, m.rate])
    ),
  set(typed: Record<string, number>) {
    form.modules = form.modules.map((m) =>
      m.module_name in typed
        ? { ...m, rate: typed[m.module_name], rate_overridden: 1 }
        : m.rate_overridden
        ? { ...m, rate: catalogueRate(m.module_name), rate_overridden: 0 }
        : m
    );
  },
});

function snapshot() {
  return JSON.stringify(form);
}

function setProposal(p: Proposal) {
  proposal.value = p;
  form.title = p.title;
  form.letter_head = p.letter_head || "";
  form.valid_till = p.valid_till || "";
  form.start_date = p.start_date || "";
  form.requirements = p.requirements || "";
  form.client_profile = { ...emptyProfile(), ...(p.client_profile || {}) };
  form.scoping = { ...emptyScoping(), ...(p.scoping || {}) };
  form.modules = (p.modules || []).map((m) => ({ ...m }));
  form.sections = p.sections.map((s) => ({ ...s }));
  form.with_price = p.with_price !== false;
  form.tax = p.quotation?.taxes_and_charges ?? null;
  savedPriceKey.value = priceKey();
  saved.value = snapshot();
}

const detail = createResource({
  url: "helpdesk.api.proposals.get_proposal",
  makeParams: () => ({ name: props.proposalId }),
  auto: true,
  onSuccess: setProposal,
});
watch(
  () => props.proposalId,
  () => {
    proposal.value = undefined;
    detail.reload();
  }
);

const isDraft = computed(() => proposal.value?.status === "Draft");
const kind = computed(() =>
  documentType(options.value, proposal.value?.document_type)
);
/** The proposal has the assistant, the scoping and the modules; the documents after it don't. */
const isProposal = computed(
  () => (proposal.value?.document_type || "Proposal") === "Proposal"
);
const statusLabel = computed(() =>
  proposal.value?.status === "Accepted"
    ? proposal.value.accepted_label || __("Accepted")
    : __(proposal.value?.status || "")
);
const editable = computed(
  () =>
    !!(isDraft.value && proposal.value?.can_write && !proposal.value.ready_on)
);
const dirty = computed(() => editable.value && snapshot() !== saved.value);

// --- the price while it is typed ---

/** What the quotation is priced from: the ERP site prices it again when this changes. */
function priceKey() {
  const s = form.scoping;
  return JSON.stringify([
    s.price_basis,
    s.app_prices,
    s.custom_price,
    s.customisations.map((c) => [c.item, c.days, c.price]),
    s.branches,
    s.branch_rate,
    s.currency,
    form.modules.map((m) => [m.module_name, m.rate]),
  ]);
}

const taxChoice = computed(
  () =>
    form.tax ??
    (proposal.value?.quotation ? null : options.value?.default_tax ?? "")
);
const taxLines = computed(() =>
  taxRows(
    taxChoice.value,
    options.value?.tax_templates,
    proposal.value?.quotation
  )
);
const discount = computed(
  () => proposal.value?.quotation?.additional_discount_percentage || 0
);

/** The quotation as it will be once saved; as saved when nothing on its price changed. */
const livePrice = computed<LivePrice | null>(() => {
  const q = proposal.value?.quotation ?? null;
  if (!editable.value || !isProposal.value) return q;
  const repriced = priceKey() !== savedPriceKey.value;
  if (!repriced && (!q || taxChoice.value === (q.taxes_and_charges ?? null)))
    return q;
  // without modules the quotation was priced by hand: its lines only change currency
  const factor =
    (proposal.value?.scoping.exchange_rate || 1) /
    (form.scoping.exchange_rate || 1);
  const items =
    repriced && form.modules.length
      ? priceLines(
          {
            ...form.scoping,
            modules: form.modules.map((m) => m.module_name),
          },
          (name) => form.modules.find((m) => m.module_name === name)?.rate || 0,
          { day: dayRate.value, branch: branchRate.value }
        )
      : (q?.items ?? []).map((l) => ({
          ...l,
          price_list_rate: times(l.price_list_rate, factor),
          amount: times(l.amount ?? 0, factor),
        }));
  if (!items.length) return q;
  return priced(
    items,
    form.scoping.currency || q?.currency || options.value?.currency || "INR",
    taxChoice.value,
    taxLines.value,
    discount.value
  );
});

/** What the AMC fees are worked out from; they follow it as it changes. */
const amcPrice = computed(() => ({
  base: livePrice.value?.net_total ?? null,
  taxRate: taxLines.value.reduce((sum, t) => sum + t.rate, 0) || null,
  currency: livePrice.value?.currency || options.value?.currency || "INR",
  proposal: proposal.value?.name,
  exchangeRate: form.scoping.exchange_rate || 1,
}));
watch(amcPrice, (to, from) => {
  if (!editable.value || to.proposal !== from.proposal) return;
  for (const section of form.sections)
    if (section.section_type === "AMC" && section.body)
      section.body = repriceAmc(
        section.body,
        from,
        to,
        from.exchangeRate / to.exchangeRate
      );
});

const canSendStatus = computed(
  () =>
    !!proposal.value?.is_latest &&
    ["Draft", "Sent", "Viewed"].includes(proposal.value.status)
);
const sendTooltip = computed(() => {
  if (dirty.value) return __("Save your changes first");
  return (
    (editable.value
      ? proposal.value?.share_blockers[0]
      : proposal.value?.send_blockers[0]) || ""
  );
});

/**
 * A draft proposal goes back to its first page (client, scoping, price) to change and update;
 * anything else to where they came from, or to the lead when opened from a link.
 */
function goBack() {
  if (isProposal.value && editable.value) {
    const toSetup = () =>
      router.push({
        name: "LeadProposalSetup",
        params: { leadId: props.leadId, proposalId: props.proposalId },
      });
    if (!dirty.value) return toSetup();
    return ask(
      __("Leave without saving?"),
      __(
        "Your changes here aren't saved. The first page shows the proposal as last saved."
      ),
      __("Leave"),
      toSetup
    );
  }
  if (window.history.state?.back) router.back();
  else router.push({ name: "Lead", params: { leadId: props.leadId } });
}
const readyTooltip = computed(() => {
  if (dirty.value) return __("Save your changes first");
  return (
    proposal.value?.share_blockers[0] ||
    __("Fix the content and numbers, then share or send it")
  );
});
const pages = computed(() => estimatePages(form.sections));

const template = computed(() =>
  options.value?.templates?.find((t) => t.name === proposal.value?.template)
);
/** Each section type's guidance from the proposal's template, as the placeholder. */
const guidance = computed(() =>
  Object.fromEntries(
    (template.value?.sections ?? []).map((s) => [
      s.section_type,
      s.guidance || "",
    ])
  )
);

const amcOptions = computed(() => [
  { label: __("None"), value: "" },
  ...(options.value?.amc_plans ?? []).map((p) => ({ label: p, value: p })),
]);

// --- letter head ---

const letterHeadOptions = computed(() => {
  const heads = options.value?.letter_heads ?? [];
  if (!heads.length) return [];
  const fallback = options.value?.default_letter_head;
  return [
    {
      label: fallback ? __("Default ({0})", fallback) : __("Default"),
      value: "",
    },
    ...heads.map((h) => ({ label: h.name, value: h.name })),
  ];
});

/** The letter head as saved; a pick not saved yet shows once saved. */
const letterHeadPreview = computed(() =>
  form.letter_head === (proposal.value?.letter_head || "")
    ? proposal.value?.letter_head_preview
    : null
);

// --- sharing: copy link, PDF, print ---

/** The ERP site's guest PDF for this proposal (a draft's through its preview). */
const pdfUrl = computed(() => {
  if (!proposal.value) return "";
  const url = new URL(proposal.value.preview_url);
  const token = url.pathname.split("/").pop();
  return `${
    url.origin
  }/api/method/tbo_smart.api.proposal_page.download_pdf?token=${token}${
    isDraft.value ? "&preview=1" : ""
  }`;
});

const shareOptions = computed(() => [
  {
    label: __("Copy link"),
    icon: "link",
    onClick: copyLink,
  },
  {
    label: __("Download PDF"),
    icon: "download",
    onClick: () => window.open(pdfUrl.value, "_blank", "noopener"),
  },
  {
    label: __("Preview link"),
    icon: "external-link",
    onClick: () =>
      window.open(proposal.value?.preview_url, "_blank", "noopener"),
  },
]);

async function writeClipboard(url: string) {
  try {
    await navigator.clipboard.writeText(url);
    toast.success(__("Link copied"));
  } catch {
    toast.info(url);
  }
}

/** A sent proposal's link is copied at once; a draft is shared (it goes out) after a confirm. */
function copyLink() {
  const p = proposal.value;
  if (!p) return;
  if (p.public_url) {
    writeClipboard(p.public_url);
    return;
  }
  if (dirty.value) {
    toast.warning(__("Save your changes first"));
    return;
  }
  if (p.share_blockers.length) {
    toast.warning(p.share_blockers[0]);
    return;
  }
  if (!p.ready_on) {
    toast.warning(__("Mark it ready first, then share it"));
    return;
  }
  ask(
    __("Share this draft?"),
    p.can_price
      ? __(
          "It goes to the client as if sent, without an email: its quotation goes out, the lead moves on, and the content is fixed. Changes after that need a revision."
        )
      : __(
          "It goes to the client as if sent, without an email, and the content is fixed. Changes after that need a revision."
        ),
    __("Share and copy link"),
    () => shareResource.submit({ name: props.proposalId })
  );
}

const shareResource = createResource({
  url: "helpdesk.api.proposals.share_proposal",
  method: "POST",
  onSuccess(d: { proposal: Proposal; url: string }) {
    setProposal(d.proposal);
    writeClipboard(d.url);
  },
  onError(e: unknown) {
    toast.error(errorText(e, __("Couldn't share it.")));
  },
});

// --- confirm ---

const confirm = reactive({
  open: false,
  title: "",
  message: "",
  action: "",
  /** the action can't be undone (a delete): its button is red */
  danger: false,
  run: null as null | (() => void),
});

function ask(
  title: string,
  message: string,
  action: string,
  run: () => void,
  danger = false
) {
  Object.assign(confirm, { open: true, title, message, action, run, danger });
}

// --- delete ---

const deleteResource = createResource({
  url: "helpdesk.api.proposals.delete_proposal",
  method: "POST",
  onSuccess() {
    toast.success(__("Draft deleted"));
    router.replace({ name: "Lead", params: { leadId: props.leadId } });
  },
  onError(e: unknown) {
    toast.error(errorText(e, __("Couldn't delete it. Try again.")));
  },
});

/** A draft only; one that went out stays on the lead's record (the ERP site refuses it too). */
function askDelete() {
  ask(
    __("Delete this draft?"),
    proposal.value?.revision_no
      ? __(
          "This version is deleted for good, with its draft quotation. The version before it stays."
        )
      : __(
          "The proposal is deleted for good, with its draft quotation. This can't be undone."
        ),
    __("Delete"),
    () => deleteResource.submit({ name: props.proposalId }),
    true
  );
}

function runConfirmed() {
  confirm.open = false;
  confirm.run?.();
}

// --- save ---

const saveResource = createResource({
  url: "helpdesk.api.proposals.save_proposal",
  method: "POST",
  onSuccess(p: Proposal) {
    if (isProposal.value) warnDropped(sentScoping, p.scoping);
    setProposal(p);
    toast.success(__("Saved"));
    showWarnings(p.warnings);
  },
  onError(e: unknown) {
    toast.error(
      errorText(e, __("Couldn't save. Check your connection and try again."))
    );
  },
});

/** the scoping the last save sent, to tell what the ERP site didn't keep */
let sentScoping: Scoping = emptyScoping();

function save() {
  if (saveResource.loading || !dirty.value) return;
  sentScoping = JSON.parse(JSON.stringify(form.scoping));
  saveResource.submit({
    name: props.proposalId,
    data: {
      title: form.title,
      letter_head: form.letter_head || null,
      valid_till: form.valid_till || null,
      sections: form.sections,
      ...(proposal.value?.dated ? { start_date: form.start_date || null } : {}),
      // a document after the proposal keeps what it copied from it
      ...(isProposal.value
        ? {
            requirements: form.requirements,
            client_profile: form.client_profile,
            scoping: form.scoping,
            modules: form.modules,
            ...(proposal.value?.with_price !== undefined
              ? { with_price: form.with_price ? 1 : 0 }
              : {}),
            ...(options.value?.tax_templates?.length && form.tax !== null
              ? { taxes_and_charges: form.tax }
              : {}),
          }
        : {}),
    },
  });
}

/** The server's new pricing and blockers, keeping unsaved edits to the text. */
function takePricing(p: Proposal) {
  const edits = dirty.value ? JSON.parse(snapshot()) : null;
  setProposal(p);
  // the tax is the one just saved with the pricing
  if (edits) Object.assign(form, edits, { tax: form.tax });
}

function onPriced(p: Proposal) {
  takePricing(p);
  toast.success(__("Pricing saved"));
}

// --- mark ready / reopen ---

const readyResource = createResource({
  url: "helpdesk.api.proposals.finalise_proposal",
  method: "POST",
  onSuccess(p: Proposal) {
    setProposal(p);
    toast.success(p.ready_on ? __("Marked ready") : __("Reopened"));
  },
  onError(e: unknown) {
    toast.error(errorText(e, __("Couldn't change it. Try again.")));
  },
});

function markReady(ready: boolean) {
  if (readyResource.loading || (ready && dirty.value)) return;
  readyResource.submit({ name: props.proposalId, ready: ready ? 1 : 0 });
}

// --- the preview beside the editor ---

/** Tailwind's xl: the editor and the preview side by side */
const wide = computed(() => screen.width >= 1280);
const scroller = ref<HTMLElement | null>(null);
const previewBox = ref<HTMLElement | null>(null);
const { height: scrollerHeight } = useElementSize(scroller);
const activeSection = ref<number | null>(null);

/**
 * Scroll the preview so the section opened or clicked into on the left shows level with
 * its card there (or the top of the preview when that card is above it), so nobody has to
 * look for it. A section the client doesn't see (off or empty) leaves the preview still.
 */
async function showInPreview(index: number, top: number) {
  activeSection.value = index;
  await nextTick();
  const box = previewBox.value;
  if (!box || !wide.value || box.scrollHeight <= box.clientHeight) return;
  const behavior = window.matchMedia("(prefers-reduced-motion: reduce)").matches
    ? "auto"
    : "smooth";
  if (form.sections[index]?.section_type === "Cover") {
    box.scrollTo({ top: 0, behavior });
    return;
  }
  const target = box.querySelector(`[data-section="${index}"]`);
  if (!target) return;
  const boxTop = box.getBoundingClientRect().top;
  const level = Math.min(Math.max(top, boxTop), boxTop + box.clientHeight / 2);
  box.scrollTo({
    top: box.scrollTop + target.getBoundingClientRect().top - level,
    behavior,
  });
}

// --- regenerate ---

const regenerating = ref<number | null>(null);

function showWarnings(warnings?: string[]) {
  for (const warning of warnings ?? []) toast.warning(warning);
}

const regenerateOne = createResource({
  url: "helpdesk.api.proposals.regenerate_section",
  method: "POST",
  onSuccess(d: {
    proposal: Proposal;
    warnings: string[];
    confirm: string | null;
  }) {
    const index = regenerating.value;
    regenerating.value = null;
    if (d.confirm && index !== null) {
      ask(__("Write over your edits?"), d.confirm, __("Write over"), () =>
        regenerateSection(index, true)
      );
      return;
    }
    setProposal(d.proposal);
    showWarnings(d.warnings);
  },
  onError(e: unknown) {
    regenerating.value = null;
    toast.error(errorText(e, __("Couldn't regenerate it.")));
  },
});

function regenerateSection(index: number, force: boolean) {
  if (dirty.value) {
    toast.warning(__("Save your changes first"));
    return;
  }
  regenerating.value = index;
  regenerateOne.submit({ name: props.proposalId, index, force: force ? 1 : 0 });
}

const regenerateAll = createResource({
  url: "helpdesk.api.proposals.regenerate_proposal",
  method: "POST",
  onSuccess(d: { proposal: Proposal; warnings: string[]; kept: string[] }) {
    setProposal(d.proposal);
    showWarnings(d.warnings);
    if (d.kept?.length)
      ask(
        __("Some sections were kept"),
        __(
          "You edited these, so they weren't rebuilt: {0}.",
          d.kept.join(", ")
        ),
        __("Rebuild them too"),
        () => regenerateProposal(true)
      );
    else toast.success(__("Regenerated"));
  },
  onError(e: unknown) {
    toast.error(errorText(e, __("Couldn't regenerate it.")));
  },
});

function regenerateProposal(force: boolean) {
  regenerateAll.submit({ name: props.proposalId, force: force ? 1 : 0 });
}

// --- revision ---

const revisionResource = createResource({
  url: "helpdesk.api.proposals.create_revision",
  method: "POST",
  onSuccess(p: Proposal) {
    toast.success(__("Version {0} created", String(p.revision_no + 1)));
    router.push({
      name: "LeadProposal",
      params: { leadId: props.leadId, proposalId: p.name },
    });
  },
  onError(e: unknown) {
    toast.error(errorText(e, __("Couldn't create the revision.")));
  },
});

// --- accepted outside the page ---

const showAccept = ref(false);
const iconSlot = computed(() => (isMobileView.value ? "icon" : "prefix"));

// --- send ---

const showPricing = ref(false);
const showSend = ref(false);
const sendError = ref("");
const sendForm = reactive({
  recipients: "",
  cc: "",
  subject: "",
  message: "",
  attach_pdf: false,
});

const auth = useAuthStore();
/** the team's template, for a proposal only: the other documents keep the ERP site's wording */
const emailTemplate = computed(() =>
  proposal.value?.document_type === "Proposal"
    ? options.value?.email_template
    : undefined
);
const isTemplated = computed(
  () => !!(emailTemplate.value?.subject || emailTemplate.value?.message)
);

function openSend() {
  const p = proposal.value;
  sendForm.recipients = p?.tracking.sent_to || p?.lead_email || "";
  sendForm.cc = "";
  const values = {
    client: p?.client || "",
    contact: p?.lead_name || p?.client || "",
    title: p?.title || "",
    my_name: auth.userName || "",
  };
  const template = emailTemplate.value;
  sendForm.subject =
    template && options.value?.email_subject
      ? fillEmailTemplate(template.subject, values)
      : "";
  sendForm.message = template
    ? fillEmailTemplate(template.message, values)
    : "";
  sendForm.attach_pdf = false;
  sendError.value = "";
  showSend.value = true;
}

function editEmailTemplate() {
  showSend.value = false;
  setActiveSettingsTab("Rates and proposals");
  showSettingsModal.value = true;
}

const sendResource = createResource({
  url: "helpdesk.api.proposals.send_proposal",
  method: "POST",
  onSuccess(p: Proposal) {
    markedForSend.value = false;
    setProposal(p);
    showSend.value = false;
    toast.success(__("Sent to {0}", p.tracking.sent_to || ""));
  },
  async onError(e: unknown) {
    sendError.value = errorText(
      e,
      __("Couldn't send it. Check your connection and try again.")
    );
    // a draft this Send marked ready goes back to a draft, so a refused send leaves nothing to undo
    if (!markedForSend.value) return;
    markedForSend.value = false;
    try {
      setProposal(
        await call("helpdesk.api.proposals.finalise_proposal", {
          name: props.proposalId,
          ready: 0,
        })
      );
    } catch {
      sendError.value +=
        " " + __("It is still marked ready; Reopen to edit it.");
    }
  },
});
/** Send marked the draft ready on the way out (undone if the send fails) */
const markedForSend = ref(false);

async function send() {
  if (sendResource.loading || readyResource.loading) return;
  sendError.value = "";
  markedForSend.value = false;
  if (!sendForm.recipients.trim()) {
    sendError.value = __("Type the client's email address.");
    return;
  }
  // a draft is marked ready on the way out (the ERP site sends only a ready one)
  if (editable.value) {
    try {
      setProposal(
        await call("helpdesk.api.proposals.finalise_proposal", {
          name: props.proposalId,
          ready: 1,
        })
      );
      markedForSend.value = true;
    } catch (e) {
      sendError.value = errorText(
        e,
        __("Couldn't mark it ready. Check your connection and try again.")
      );
      return;
    }
  }
  sendResource.submit({
    name: props.proposalId,
    recipients: sendForm.recipients,
    cc: sendForm.cc,
    subject: sendForm.subject,
    message: sendForm.message,
    attach_pdf: sendForm.attach_pdf ? 1 : 0,
  });
}
</script>
