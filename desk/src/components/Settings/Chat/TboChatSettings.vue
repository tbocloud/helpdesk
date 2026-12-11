<template>
  <SettingsLayoutBase
    :title="__('TBO Chat')"
    :description="
      __(
        'Customers\' chats come straight to TBO Support: each WhatsApp number, Facebook Page, Instagram account and website is an HD Messaging Account. Here: WhatsApp outreach to leads.'
      )
    "
  >
    <template #content>
      <WhatsAppSettings />
    </template>
  </SettingsLayoutBase>
</template>

<script setup lang="ts">
// Chatwoot's connection, staff sign-in to it and the copy of its history were here until it was
// switched off (phase 36.6b)
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import { __ } from "@/translation";
import WhatsAppSettings from "./WhatsAppSettings.vue";
</script>
