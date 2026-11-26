import { reactive } from 'vue'

// Harness auth store: the view only needs an authenticated member with the
// permissions the real app grants to a support agent.
export const authStore = reactive({
  status: 'authenticated',
  session: {
    permissions: [
      'messages.read',
      'conversations.update',
      'conversations.assign',
      'messages.send',
      'files.write',
      'connections.read',
      'members.read',
      'quick_replies.read',
      'messages.reconcile',
    ],
  },
  initialize: async () => {},
})
