import { computed, h, markRaw, ref, type Component, type VNode } from "vue";
import Agents from "./Agents.vue";
import EmailConfig from "./EmailConfig.vue";
import TeamsConfig from "./Teams/TeamsConfig.vue";
import Sla from "./Sla/Sla.vue";
import HolidayList from "./Holiday/Holiday.vue";
import FieldDependencyConfig from "./FieldDependency/FieldDependencyConfig.vue";
import InviteAgents from "./InviteAgents.vue";
import InviteEmployees from "./InviteEmployees.vue";
import LucideMail from "~icons/lucide/mail";
import LucideMailCheck from "~icons/lucide/mail-check";
import LucideMailOpen from "~icons/lucide/mail-open";
import LucideUser from "~icons/lucide/user";
import LucideUserPlus from "~icons/lucide/user-plus";
import LucideUsers from "~icons/lucide/users";
import ShieldCheck from "~icons/lucide/shield-check";
import Briefcase from "~icons/lucide/briefcase";
import AssignmentRules from "./Assignment Rules/AssignmentRules.vue";
import Settings from "~icons/lucide/settings-2";
import {
  ERPNextSettingsIcon,
  FieldDependencyIcon,
  PhoneIcon,
  SlidersIcon,
} from "@/components/icons";
import ERPNextIntegrationSettings from "@/components/erpnext-integration/ERPNextIntegrationSettings.vue";
import TelephonyPage from "./Telephony/TelephonyPage.vue";
import { EmailNotifications } from "./EmailNotifications";
import { __ } from "@/translation";
import SavedReplies from "./SavedReplies/SavedReplies.vue";
import { Avatar } from "frappe-ui";
import { useAuthStore } from "@/stores/auth";
import General from "./General/General.vue";
import SettingsGear from "~icons/lucide/settings";
import SavedReplyIcon from "../icons/SavedReplyIcon.vue";
import ProfilePage from "./Profile/ProfilePage.vue";
import Preferences from "./Preferences/Preferences.vue";
import ContentSettings from "./Content/ContentSettings.vue";
import TaskSettings from "./Tasks/TaskSettings.vue";
import LucideFileSignature from "~icons/lucide/file-signature";
import LucideListChecks from "~icons/lucide/list-checks";
import FollowUpSettings from "./FollowUps/FollowUpSettings.vue";
import StandupSettings from "./Standup/StandupSettings.vue";
import LucideBellRing from "~icons/lucide/bell-ring";
import IntakeSettings from "./Intake/IntakeSettings.vue";
import LucideInbox from "~icons/lucide/inbox";
import FileStorageSettings from "./FileStorage/FileStorageSettings.vue";
import CRMSettings from "./CRM/CRMSettings.vue";
import LucideHandshake from "~icons/lucide/handshake";
import LucideHardDrive from "~icons/lucide/hard-drive";
import LucideCalendarDays from "~icons/lucide/calendar-days";
import LucideBuilding2 from "~icons/lucide/building-2";
import Departments from "./Departments/Departments.vue";
import RecruitmentEmails from "./Recruitment/RecruitmentEmails.vue";
import LetterSignature from "./Recruitment/LetterSignature.vue";
import LucideSignature from "~icons/lucide/signature";
import SignoffTemplates from "./Signoff/SignoffTemplates.vue";
import AmcAgreementTemplates from "./Amc/AmcAgreementTemplates.vue";
import LucideClipboardCheck from "~icons/lucide/clipboard-check";
import ChatSettings from "./Chat/ChatSettings.vue";
import TboChatSettings from "./Chat/TboChatSettings.vue";
import LucideMessageCircle from "~icons/lucide/message-circle";
import LucideMessagesSquare from "~icons/lucide/messages-square";
import GitHubSettings from "./GitHub/GitHubSettings.vue";
import MetaLeadAdsSettings from "./Meta/MetaLeadAdsSettings.vue";
import MetaSettings from "./Meta/MetaSettings.vue";
import LucideMegaphone from "~icons/lucide/megaphone";
import LucideShare2 from "~icons/lucide/share-2";
import PostizSettings from "./Postiz/PostizSettings.vue";
import LucideRadioTower from "~icons/lucide/radio-tower";
import SalesSettings from "./Sales/SalesSettings.vue";
import LucideReceipt from "~icons/lucide/receipt";
import LucideGitPullRequest from "~icons/lucide/git-pull-request";

import DivisionAgents from "./Divisions/DivisionAgents.vue";
import DivisionInvite from "./Divisions/DivisionInvite.vue";
import DivisionLeadSetup from "./Divisions/DivisionLeadSetup.vue";
import Divisions from "./Divisions/Divisions.vue";
import AuditLog from "./Divisions/AuditLog.vue";
import CompanyRoles from "./Divisions/CompanyRoles.vue";
import LucideGlobe from "~icons/lucide/globe";
import LucideScrollText from "~icons/lucide/scroll-text";

export const showSettingsModal = ref(false);

const auth = useAuthStore();

export interface SettingsTab {
  label: string;
  icon: Component | VNode;
  component: Component;
  condition?: () => boolean;
}

interface SettingsGroup {
  label: string;
  condition?: () => boolean;
  items: SettingsTab[];
}

export const tabs = computed(() => {
  const _tabs: SettingsGroup[] = [
    {
      label: __("Account"),
      items: [
        {
          label: __("Profile"),
          icon: h(Avatar, {
            image: auth.userImage,
            label: auth.userName,
            size: "xs",
          }),
          component: markRaw(ProfilePage),
        },
        {
          label: __("Preferences"),
          icon: markRaw(SlidersIcon),
          component: markRaw(Preferences),
        },
      ],
    },
    // the divisions (docs/companies.md): Super Admins run every one, a division's own
    // admins theirs; helpdesk.api.divisions checks the roles itself
    {
      label: __("Central administration"),
      condition: () => auth.canManageDivisions,
      items: [
        {
          label: __("Companies"),
          icon: markRaw(LucideGlobe),
          component: markRaw(Divisions),
        },
        // a division's own admins: its people and invites only (docs/companies.md)
        {
          label: __("Agents"),
          icon: markRaw(LucideUser),
          component: markRaw(DivisionAgents),
          condition: () => !auth.isAdmin && !auth.isManager,
        },
        {
          label: __("Invite Agents"),
          icon: markRaw(LucideUserPlus),
          component: markRaw(DivisionInvite),
          condition: () => !auth.isAdmin && !auth.isManager,
        },
        // lead departments and Lead Bank referral on the ERP site, for the admin's company;
        // admins and managers have them in Settings → CRM
        {
          label: __("Lead setup"),
          icon: markRaw(LucideHandshake),
          component: markRaw(DivisionLeadSetup),
          condition: () =>
            !auth.isAdmin && !auth.isManager && auth.isActiveDivisionAdmin,
        },
        // each company's roles and what they open (docs/companies.md); Super Admins and
        // Company Super Admins
        {
          label: __("Roles & permissions"),
          icon: markRaw(LucideShieldCheck),
          component: markRaw(CompanyRoles),
          condition: () => auth.canManageCompanyRoles,
        },
        {
          label: __("Audit log"),
          icon: markRaw(LucideScrollText),
          component: markRaw(AuditLog),
          condition: () => auth.isSuperAdmin,
        },
      ],
    },
    {
      label: __("Email Settings"),
      condition: () => auth.isAdmin || auth.isManager,
      items: [
        {
          label: __("Email Accounts"),
          icon: markRaw(LucideMail),
          component: markRaw(EmailConfig),
        },
        {
          label: __("Email Notifications"),
          icon: markRaw(LucideMailOpen),
          component: markRaw(EmailNotifications),
        },
      ],
    },
    {
      label: __("App Settings"),
      items: [
        {
          label: __("General"),
          icon: markRaw(SettingsGear),
          component: markRaw(General),
          condition: () => auth.isAdmin,
        },
        {
          label: __("Agents"),
          icon: markRaw(LucideUser),
          component: markRaw(Agents),
          condition: () => auth.isAdmin || auth.isManager,
        },
        {
          label: __("Invite Agents"),
          icon: markRaw(LucideUserPlus),
          component: markRaw(InviteAgents),
          condition: () => auth.isAdmin || auth.isManager,
        },
        // an HR Manager's own two (docs/employee-onboarding.md)
        {
          label: __("Employees"),
          icon: markRaw(LucideUser),
          component: markRaw(Agents),
          condition: () => auth.isHrOnboarding,
        },
        {
          label: __("Invite employees"),
          icon: markRaw(LucideUserPlus),
          component: markRaw(InviteEmployees),
          condition: () => auth.isHrOnboarding,
        },
        {
          label: __("Recruitment emails"),
          icon: markRaw(LucideMailCheck),
          component: markRaw(RecruitmentEmails),
          // helpdesk.api.recruitment_emails checks the same people
          condition: () =>
            auth.isAdmin || auth.isManager || auth.isHrOnboarding,
        },
        {
          label: __("Letter signature"),
          icon: markRaw(LucideSignature),
          component: markRaw(LetterSignature),
          // helpdesk.api.hr_letter_settings checks the same people
          condition: () =>
            auth.isAdmin || auth.isManager || auth.isHrOnboarding,
        },
        {
          label: __("Teams"),
          icon: markRaw(LucideUsers),
          component: markRaw(TeamsConfig),
          condition: () => auth.isAdmin || auth.isManager,
        },
        {
          label: __("Departments"),
          icon: markRaw(LucideBuilding2),
          component: markRaw(Departments),
          condition: () => auth.isAdmin || auth.isManager,
        },
        {
          label: __("SLA Policies"),
          icon: markRaw(ShieldCheck),
          component: markRaw(Sla),
          condition: () => auth.isAdmin || auth.isManager,
        },
        {
          label: __("Business Holidays"),
          icon: markRaw(Briefcase),
          component: markRaw(HolidayList),
          condition: () => auth.isAdmin || auth.isManager,
        },
        {
          label: __("Assignment Rules"),
          icon: markRaw(h(Settings, { class: "rotate-90" })),
          component: markRaw(AssignmentRules),
          condition: () => auth.isAdmin || auth.isManager,
        },
        {
          label: __("Field Dependencies"),
          icon: markRaw(FieldDependencyIcon),
          component: markRaw(FieldDependencyConfig),
          condition: () => auth.isAdmin || auth.isManager,
        },
        {
          label: __("Saved Replies"),
          icon: markRaw(SavedReplyIcon),
          component: markRaw(SavedReplies),
        },
        {
          label: __("Content"),
          icon: markRaw(LucideCalendarDays),
          component: markRaw(ContentSettings),
          condition: () =>
            auth.isAdmin || auth.isManager || auth.isProjectManager,
        },
        {
          label: __("Sign-off templates"),
          icon: markRaw(LucideClipboardCheck),
          component: markRaw(SignoffTemplates),
          // System Managers only (TBO's Sign-off requirements, Roles)
          condition: () => auth.isAdmin,
        },
        {
          label: __("AMC agreements"),
          icon: markRaw(LucideFileSignature),
          component: markRaw(AmcAgreementTemplates),
          // the doctype is writable by System Managers and Agent Managers
          condition: () => auth.isAdmin || auth.isManager,
        },
        {
          label: __("Tasks"),
          icon: markRaw(LucideListChecks),
          component: markRaw(TaskSettings),
          // HD Work Settings is writable by System Managers only
          condition: () => auth.isAdmin,
        },
        {
          label: __("Follow-ups"),
          icon: markRaw(LucideBellRing),
          component: markRaw(FollowUpSettings),
          // HD Follow Up Settings: System Managers and Agent Managers
          condition: () => auth.isAdmin || auth.isManager,
        },
        {
          label: __("Stand-up"),
          icon: markRaw(LucideMessagesSquare),
          component: markRaw(StandupSettings),
          // HD Standup Settings through helpdesk.api.standup, which checks the roles
          condition: () => auth.isAdmin || auth.isManager,
        },
        {
          label: __("Rates and proposals"),
          icon: markRaw(LucideReceipt),
          component: markRaw(SalesSettings),
          // read live from the ERP site, which decides who may change them
          condition: () => auth.canUseLeads,
        },
        {
          label: __("Ticket intake"),
          icon: markRaw(LucideInbox),
          component: markRaw(IntakeSettings),
          // HD Intake Settings through helpdesk.api.intake, which checks the roles
          condition: () => auth.isAdmin || auth.isManager,
        },
      ],
    },
    {
      label: __("Integrations"),
      items: [
        {
          label: __("Telephony"),
          icon: markRaw(PhoneIcon),
          component: markRaw(TelephonyPage),
          // Twilio and Exotel with the telephony app; MyOperator for admins who use leads
          condition: () =>
            auth.telephonyInstalled ||
            (auth.canUseLeads && (auth.isAdmin || auth.isManager)),
        },
        {
          label: __("Chat & Teams"),
          icon: markRaw(LucideMessagesSquare),
          component: markRaw(ChatSettings),
          // HD Chat Settings through helpdesk.api.chat_settings, which checks the roles
          condition: () => auth.isAdmin || auth.isManager,
        },
        {
          label: __("TBO Chat"),
          icon: markRaw(LucideMessageCircle),
          component: markRaw(TboChatSettings),
          // HD Chatwoot Settings is writable by System Managers only
          condition: () => auth.isAdmin,
        },
        {
          label: __("GitHub"),
          icon: markRaw(LucideGitPullRequest),
          component: markRaw(GitHubSettings),
          // HD GitHub Settings through helpdesk.api.github_settings, which checks the roles
          condition: () => auth.isAdmin || auth.isManager,
        },
        {
          label: __("Meta"),
          icon: markRaw(LucideShare2),
          component: markRaw(MetaSettings),
          // HD Meta Settings through helpdesk.api.meta, which checks System Manager
          condition: () => auth.isAdmin,
        },
        {
          label: __("Lead ads"),
          icon: markRaw(LucideMegaphone),
          component: markRaw(MetaLeadAdsSettings),
          // HD Meta Settings' lead fields through helpdesk.api.meta, which checks System Manager
          condition: () => auth.isAdmin,
        },
        {
          label: __("Postiz"),
          icon: markRaw(LucideRadioTower),
          component: markRaw(PostizSettings),
          // HD Postiz Settings through helpdesk.api.postiz, which checks System Manager
          condition: () => auth.isAdmin,
        },
        {
          label: __("File storage"),
          icon: markRaw(LucideHardDrive),
          component: markRaw(FileStorageSettings),
          condition: () => auth.isAdmin,
        },
        {
          label: __("ERPNext"),
          icon: markRaw(ERPNextSettingsIcon),
          component: markRaw(ERPNextIntegrationSettings),
          condition: () => auth.isAdmin || auth.isManager,
        },
        {
          label: __("CRM"),
          icon: markRaw(LucideHandshake),
          component: markRaw(CRMSettings),
          condition: () => auth.isAdmin || auth.isManager,
        },
      ],
    },
  ];

  return _tabs.filter((tab) => {
    if (tab.condition && !tab.condition()) return false;
    if (tab.items) {
      tab.items = tab.items.filter((item) => {
        if (item.condition && !item.condition()) return false;
        return true;
      });
    }
    return true;
  });
});

export const activeTab = ref(tabs.value[0].items[0]);

export const nextActiveTab = ref<SettingsTab | null>(null);

export const disableSettingModalOutsideClick = ref(false);

type TabName =
  | "Profile"
  | "Preferences"
  | "Divisions"
  | "Audit log"
  | "Email Accounts"
  | "Email Notifications"
  | "General"
  | "Agents"
  | "Invite Agents"
  | "Employees"
  | "Invite employees"
  | "Lead setup"
  | "Recruitment emails"
  | "Letter signature"
  | "Teams"
  | "Departments"
  | "SLA Policies"
  | "Business Holidays"
  | "Assignment Rules"
  | "Field Dependencies"
  | "Telephony"
  | "ERPNext"
  | "Saved Replies"
  | "Content"
  | "Tasks"
  | "Follow-ups"
  | "Stand-up"
  | "Ticket intake"
  | "Rates and proposals"
  | "Chat & Teams"
  | "TBO Chat"
  | "GitHub"
  | "Meta"
  | "Lead ads"
  | "Sign-off templates"
  | "File storage"
  | "Rates and proposals"
  | "CRM";

export const setActiveSettingsTab = (tabName: TabName) => {
  activeTab.value =
    (tabName &&
      tabs.value
        .map((tab) => tab.items)
        .flat()
        .find((tab) => tab.label == __(tabName))) ||
    tabs.value[0].items[0];
};
