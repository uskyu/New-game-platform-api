<script setup>
import { computed } from 'vue'
import { formatShortDate } from '@/utils/display'
import { resolveConversationTitle } from '@/utils/chat'
import { useAuthStore } from '@/stores/auth'
import { useChatStore } from '@/stores/chat'
import ChatUnreadBadge from './ChatUnreadBadge.vue'

const authStore = useAuthStore()
const chatStore = useChatStore()
const currentUserId = computed(() => authStore.user?.id || null)

const props = defineProps({
  conversations: {
    type: Array,
    default: () => [],
  },
  activeConversationId: {
    type: [Number, String],
    default: null,
  },
  loading: {
    type: Boolean,
    default: false,
  },
  emptyTitle: {
    type: String,
    default: '暂无对话',
  },
  emptyDescription: {
    type: String,
    default: '新会话会出现在这里。',
  },
})

const emit = defineEmits(['select', 'toggle-pin'])

const sortedItems = computed(() => [...(props.conversations || [])].sort((left, right) => {
  const pinDifference = Number(Boolean(right.is_pinned)) - Number(Boolean(left.is_pinned))
  if (pinDifference !== 0) return pinDifference
  return new Date(right.last_message_at || right.updated_at || right.created_at || 0).getTime()
    - new Date(left.last_message_at || left.updated_at || left.created_at || 0).getTime()
}))

function getTitle(conversation) {
  return resolveConversationTitle(conversation, currentUserId.value)
}

const RANK_PLACEHOLDERS = new Set(['未指定', '不限', '—', '-'])

function normalizeRank(value) {
  const text = String(value ?? '').trim()
  return RANK_PLACEHOLDERS.has(text) ? '' : text
}

function getSubtitle(conversation) {
  const order = conversation?.order
  if (!order) {
    return '站内会话'
  }

  const gameName = String(order.game_name ?? '').trim() || '代练订单'
  const currentRank = normalizeRank(order.current_rank)
  const targetRank = normalizeRank(order.target_rank)
  const rankLabel = currentRank && targetRank
    ? `${currentRank} → ${targetRank}`
    : (currentRank || targetRank)

  const parts = [gameName]
  if (rankLabel) parts.push(rankLabel)
  if (order.id !== null && order.id !== undefined && order.id !== '') {
    parts.push(`订单 #${order.id}`)
  }
  return parts.join(' · ')
}

function getPreview(conversation) {
  return conversation.last_message_preview || '还没有消息'
}

function getAvatarLabel(conversation) {
  const title = getTitle(conversation)
  return title.slice(0, 1).toUpperCase()
}

function getTimestamp(conversation) {
  return formatShortDate(
    conversation.last_message_at
      || conversation.updated_at
      || conversation.created_at
  )
}

function isCurrentUserParticipant(participant, userId) {
  if (userId === null || userId === undefined || userId === '') return false
  const participantUserId = participant?.user?.id ?? participant?.user_id
  if (
    participantUserId === null
    || participantUserId === undefined
    || participantUserId === ''
  ) {
    return false
  }
  return String(participantUserId) === String(userId)
}

function hasAdmin(conversation) {
  const currentId = currentUserId.value
  return (conversation.participants || [])
    .some((participant) => {
      // 当前登录者自己也是管理员时，不能给每条会话都挂“管理员”标签。
      if (isCurrentUserParticipant(participant, currentId)) return false
      return participant.user?.role === 'ADMIN' || participant.role_snapshot === 'ADMIN'
    })
}

function handleSelect(conversation) {
  emit('select', conversation)
}

async function handleTogglePin(event, conversation) {
  event.stopPropagation()
  await chatStore.toggleConversationPinned(conversation)
}
</script>

<template>
  <div class="chat-conversation-list">
    <div
      v-if="loading && !sortedItems.length"
      class="space-y-1.5"
      aria-busy="true"
    >
      <div v-for="n in 3" :key="`conv-skeleton-${n}`" class="chat-conversation-card cursor-default" aria-hidden="true">
        <div class="flex items-center gap-2.5">
          <div class="skeleton h-8 w-8 shrink-0 !rounded-tile"></div>
          <div class="min-w-0 flex-1 space-y-2">
            <div class="flex items-center justify-between gap-4">
              <div class="skeleton-line h-3.5 w-1/3"></div>
              <div class="skeleton-line h-3 w-16 shrink-0"></div>
            </div>
            <div class="skeleton-line h-3 w-2/3"></div>
          </div>
        </div>
      </div>
    </div>

    <div
      v-else-if="!sortedItems.length"
      class="empty-state !py-10"
    >
      <div class="empty-state__icon" aria-hidden="true">💬</div>
      <p class="empty-state__title">{{ emptyTitle }}</p>
      <p class="empty-state__copy">{{ emptyDescription }}</p>
    </div>

    <div v-else class="space-y-1.5">
      <div
        v-for="conversation in sortedItems"
        :key="conversation.id"
        class="chat-conversation-card group"
        :class="{
          'chat-conversation-card-active': Number(activeConversationId) === Number(conversation.id),
        }"
      >
        <button
          type="button"
          class="chat-conversation-main rounded-tile focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-inset"
          :aria-label="`打开与${getTitle(conversation)}的对话`"
          @click="handleSelect(conversation)"
        >
          <div class="chat-avatar">
            {{ getAvatarLabel(conversation) }}
          </div>

          <div class="min-w-0 flex-1">
            <div class="flex min-w-0 items-center justify-between gap-2">
              <div class="flex min-w-0 items-center gap-1.5">
                  <p class="truncate text-sm font-semibold text-ink-1">
                    {{ getTitle(conversation) }}
                  </p>
                  <span
                    v-if="hasAdmin(conversation)"
                    class="rounded-full bg-warning-soft px-2 py-0.5 text-[10px] font-semibold uppercase tracking-[0.12em] text-warning"
                  >
                    管理员
                  </span>
              </div>

              <div class="flex shrink-0 items-center gap-1.5">
                <span class="whitespace-nowrap text-[11px] text-ink-3">{{ getTimestamp(conversation) }}</span>
                <ChatUnreadBadge :count="Number(conversation.unread_count || 0)" />
              </div>
            </div>

            <div class="mt-0.5 flex min-w-0 items-center gap-2">
              <p class="min-w-0 flex-1 truncate text-xs text-ink-2">
                {{ getPreview(conversation) }}
              </p>
              <span
                v-if="conversation.order?.id"
                class="shrink-0 text-[10px] text-ink-3"
                :title="getSubtitle(conversation)"
              >
                #{{ conversation.order.id }}
              </span>
            </div>
          </div>
        </button>

        <button
          type="button"
          class="chat-conversation-pin-control"
          :title="conversation.is_pinned ? '取消置顶' : '置顶会话'"
          :aria-label="conversation.is_pinned ? '取消置顶' : '置顶会话'"
          @click="handleTogglePin($event, conversation)"
        >
          <svg viewBox="0 0 24 24" class="h-4 w-4" :class="conversation.is_pinned ? 'text-warning' : ''" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
            <path stroke-linecap="round" stroke-linejoin="round" d="m14 4 6 6-3 1-4 5v4l-2-2-2 2v-4l-5-5-1-3 6 1 5-5z" />
          </svg>
        </button>
      </div>
    </div>
  </div>
</template>
