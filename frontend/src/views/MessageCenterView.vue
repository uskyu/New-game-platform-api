<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import ChatConversationList from '@/components/chat/ChatConversationList.vue'
import ChatUnreadBadge from '@/components/chat/ChatUnreadBadge.vue'
import CompactPagination from '@/components/CompactPagination.vue'
import { useChatStore } from '@/stores/chat'
import { useNotificationsStore } from '@/stores/notifications'
import { formatCount, parseDate } from '@/utils/display'

const route = useRoute()
const router = useRouter()
const chatStore = useChatStore()
const notifStore = useNotificationsStore()

const activeTab = ref(route.query.tab === 'notifications' ? 'notifications' : 'chat')
const notifPage = ref(1)
const showUnreadOnly = ref(false)

const conversations = computed(() => chatStore.conversations)
const chatLoading = computed(() => chatStore.loading)
const chatUnread = computed(() => Number(chatStore.unreadTotal || 0))
const chatTotal = computed(() => Number(chatStore.conversationsTotal || 0))
const chatHasMore = computed(() => Boolean(chatStore.hasMoreConversations))
const chatLoadingMore = computed(() => Boolean(chatStore.conversationsLoadingMore))

const notifications = computed(() => notifStore.notifications)
const notifTotal = computed(() => notifStore.total)
const notifUnread = computed(() => Number(notifStore.unreadCount || 0))
const notifLoading = computed(() => notifStore.loading)
const notifPageCount = computed(() => {
  const pageCount = Math.ceil(Number(notifTotal.value) / 20)
  return Number.isFinite(pageCount) && pageCount > 0 ? pageCount : 1
})

const notifUnreadSummary = computed(() => (
  notifUnread.value > 0
    ? `${formatCount(notifUnread.value)} 条未读`
    : '全部已读'
))

const NOTIFICATION_TYPE_META = {
  ORDER_ACCEPTED: { icon: '📋', label: '接单通知' },
  ORDER_DELIVERED: { icon: '📦', label: '交付通知' },
  ORDER_CONFIRMED: { icon: '✅', label: '完成通知' },
  ORDER_DISPUTED: { icon: '⚠️', label: '争议通知' },
  ORDER_CANCELLED: { icon: '❌', label: '取消通知' },
  ORDER_CANCEL_REQUESTED: { icon: '🤝', label: '取消申请待确认' },
  ORDER_CANCEL_REQUEST_RESOLVED: { icon: '🤝', label: '取消协商结果' },
  NEW_MESSAGE: { icon: '💬', label: '消息通知' },
  APPLICATION_APPROVED: { icon: '🎉', label: '申请通过' },
  APPLICATION_REJECTED: { icon: '😞', label: '申请拒绝' },
  REVIEW_RECEIVED: { icon: '⭐', label: '评价通知' },
  SYSTEM_ANNOUNCEMENT: { icon: '📢', label: '系统公告' },
}

function typeMeta(type) {
  return NOTIFICATION_TYPE_META[type] || { icon: '🔔', label: '通知' }
}

function formatTime(dateStr) {
  if (!dateStr) return ''
  const d = parseDate(dateStr)
  const now = new Date()
  const diffMs = now - d
  const diffMin = Math.floor(diffMs / 60000)
  if (diffMin < 1) return '刚刚'
  if (diffMin < 60) return `${diffMin} 分钟前`
  const diffHours = Math.floor(diffMin / 60)
  if (diffHours < 24) return `${diffHours} 小时前`
  const diffDays = Math.floor(diffHours / 24)
  if (diffDays < 7) return `${diffDays} 天前`
  return d.toLocaleDateString('zh-CN')
}

function switchTab(tab) {
  activeTab.value = tab
  router.replace({ query: { ...route.query, tab } })
}

function openConversation(conversation) {
  router.push({ name: 'chat-detail', params: { id: conversation.id } })
}

async function loadMoreChat() {
  await chatStore.loadMoreConversations()
}

async function loadNotifPage(p = 1) {
  notifPage.value = p
  await notifStore.fetchNotifications({ page: p, unreadOnly: showUnreadOnly.value })
}

async function toggleUnreadFilter() {
  showUnreadOnly.value = !showUnreadOnly.value
  await loadNotifPage(1)
}

async function handleNotifClick(n) {
  if (!n.is_read) {
    await notifStore.markRead(n.id)
  }
  if (n.link) {
    router.push(n.link)
  }
}

async function handleMarkAllRead() {
  await notifStore.markAllRead()
}

onMounted(async () => {
  await Promise.all([
    chatStore.fetchConversations(),
    chatStore.fetchUnreadSummary(),
    loadNotifPage(1),
  ])
})
</script>

<template>
  <div class="page-shell message-center-page">
    <section class="surface-card message-center-toolbar p-4 sm:p-5" aria-label="消息中心工具栏">
      <div class="message-center-toolbar-scroll">
        <div class="message-center-toolbar-row">
          <h1 class="shrink-0 text-base font-semibold text-ink-1 sm:text-lg">消息中心</h1>

          <div class="tab-bar message-center-tabs" role="group" aria-label="消息中心分类">
            <button
              type="button"
              class="message-center-tab flex items-center gap-1.5"
              :class="activeTab === 'chat' ? 'tab-pill-active' : 'tab-pill'"
              :aria-pressed="activeTab === 'chat'"
              @click="switchTab('chat')"
            >
              <span>聊天</span>
              <ChatUnreadBadge :count="chatUnread" />
            </button>
            <button
              type="button"
              class="message-center-tab flex items-center gap-1.5"
              :class="activeTab === 'notifications' ? 'tab-pill-active' : 'tab-pill'"
              :aria-pressed="activeTab === 'notifications'"
              @click="switchTab('notifications')"
            >
              <span>通知</span>
              <ChatUnreadBadge :count="notifUnread" />
            </button>
          </div>

          <span
            v-if="activeTab === 'chat' && chatTotal > 0"
            class="hidden shrink-0 text-xs text-ink-3 md:inline-flex"
          >
            {{ formatCount(chatTotal) }} 个对话
          </span>
          <span
            v-else-if="activeTab === 'notifications'"
            class="hidden shrink-0 text-xs text-ink-3 md:inline-flex"
          >
            {{ formatCount(notifTotal) }} 条通知 · {{ notifUnreadSummary }}
          </span>

          <template v-if="activeTab === 'notifications'">
            <button
              type="button"
              class="btn-ghost message-center-action !px-3"
              :class="showUnreadOnly ? 'ring-1 ring-primary' : ''"
              :aria-pressed="showUnreadOnly"
              @click="toggleUnreadFilter"
            >
              {{ showUnreadOnly ? '查看全部' : '只看未读' }}
            </button>
            <button
              v-if="notifUnread > 0"
              type="button"
              class="btn-secondary message-center-action !px-3"
              @click="handleMarkAllRead"
            >
              全部已读
            </button>
          </template>
          <router-link
            v-else
            to="/orders"
            class="btn-ghost message-center-action !px-3"
          >
            返回订单
          </router-link>
        </div>
      </div>
    </section>

    <!-- Chat Tab -->
    <template v-if="activeTab === 'chat'">
      <section class="space-y-2.5">
        <ChatConversationList
          :conversations="conversations"
          :loading="chatLoading"
          @select="openConversation"
        />

        <div v-if="chatHasMore" class="flex justify-center pt-1">
          <button
            type="button"
            class="btn-secondary min-h-[44px] !px-5"
            :disabled="chatLoadingMore"
            @click="loadMoreChat"
          >
            {{ chatLoadingMore ? '加载中...' : '加载更早的对话' }}
          </button>
        </div>
      </section>
    </template>

    <!-- Notifications Tab -->
    <template v-if="activeTab === 'notifications'">
      <section v-if="notifLoading" class="space-y-2" aria-busy="true">
        <div v-for="n in 5" :key="`notif-skeleton-${n}`" class="message-notification-skeleton">
          <div class="skeleton h-6 w-6 shrink-0 !rounded-full"></div>
          <div class="min-w-0 flex-1 space-y-2">
            <div class="flex items-center justify-between gap-3">
              <div class="skeleton-line h-3.5 w-2/3"></div>
              <div class="skeleton-line h-3 w-12 shrink-0"></div>
            </div>
            <div class="skeleton-line h-3 w-4/5"></div>
          </div>
        </div>
      </section>

      <section v-else-if="notifications.length === 0" class="empty-state !py-14">
        <div class="empty-state__icon" aria-hidden="true">🔔</div>
        <h2 class="empty-state__title">暂无通知</h2>
        <p class="empty-state__copy">订单进展和系统公告都会推送到这里。</p>
      </section>

      <section v-else class="space-y-2">
        <button
          v-for="n in notifications"
          :key="n.id"
          type="button"
          class="surface-card message-notification-card flex w-full items-start gap-3 !rounded-tile p-4 text-left transition-colors duration-base hover:bg-surface-3 sm:gap-4 sm:p-5"
          :class="n.is_read ? 'opacity-60' : 'border-l-2 !border-l-primary'"
          @click="handleNotifClick(n)"
        >
          <span class="shrink-0 text-lg" aria-hidden="true">{{ typeMeta(n.type).icon }}</span>
          <div class="min-w-0 flex-1">
            <div class="flex min-w-0 items-center gap-2">
              <span class="shrink-0 text-[11px] text-primary">{{ typeMeta(n.type).label }}</span>
              <h2 class="min-w-0 flex-1 truncate text-sm font-semibold text-ink-1">{{ n.title }}</h2>
              <span class="shrink-0 whitespace-nowrap text-[11px] text-ink-3">{{ formatTime(n.created_at) }}</span>
              <span
                v-if="!n.is_read"
                class="h-2 w-2 shrink-0 rounded-full bg-primary"
                role="img"
                aria-label="未读"
              ></span>
            </div>
            <p class="message-notification-content mt-1 line-clamp-2 text-sm leading-5 text-ink-2">
              {{ n.content }}
            </p>
          </div>
        </button>
      </section>

      <CompactPagination
        :page="notifPage"
        :page-count="notifPageCount"
        :total="notifTotal"
        @change="loadNotifPage"
      />
    </template>
  </div>
</template>
