<template>
  <div class="space-y-6">
    <div class="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
      <div>
        <h2 class="text-xl font-bold text-white mb-2">GPT账号</h2>
        <p class="text-sm text-gray-400">
          已注册成功的账号会单独记录在这里；Codex 是否登录成功不影响入表。
        </p>
      </div>
      <div class="flex flex-wrap gap-2">
        <button
          @click="loadAccounts"
          :disabled="loading"
          class="px-4 py-2 bg-gray-800 hover:bg-gray-700 text-sm text-gray-200 rounded-lg border border-gray-700 transition disabled:opacity-50"
        >
          {{ loading ? '刷新中...' : '刷新' }}
        </button>
        <button
          @click="downloadExport"
          :disabled="exporting"
          class="px-4 py-2 bg-blue-600 hover:bg-blue-500 text-sm text-white rounded-lg transition disabled:opacity-50"
        >
          {{ exporting ? '导出中...' : '导出全部' }}
        </button>
      </div>
    </div>

    <div class="grid grid-cols-2 md:grid-cols-4 gap-4">
      <div class="bg-gray-900 border border-gray-800 rounded-xl p-4">
        <div class="text-sm text-gray-400">总数</div>
        <div class="text-3xl font-bold mt-1 text-white">{{ accounts.length }}</div>
      </div>
      <div class="bg-gray-900 border border-gray-800 rounded-xl p-4">
        <div class="text-sm text-gray-400">有密码</div>
        <div class="text-3xl font-bold mt-1 text-emerald-400">{{ passwordCount }}</div>
      </div>
      <div class="bg-gray-900 border border-gray-800 rounded-xl p-4">
        <div class="text-sm text-gray-400">已留认证</div>
        <div class="text-3xl font-bold mt-1 text-cyan-400">{{ authCount }}</div>
      </div>
      <div class="bg-gray-900 border border-gray-800 rounded-xl p-4">
        <div class="text-sm text-gray-400">无密码</div>
        <div class="text-3xl font-bold mt-1 text-amber-400">{{ accounts.length - passwordCount }}</div>
      </div>
    </div>

    <div v-if="message" class="px-4 py-3 rounded-lg text-sm border" :class="messageClass">
      {{ message }}
    </div>

    <div class="bg-gray-900 border border-gray-800 rounded-xl overflow-hidden">
      <div class="overflow-x-auto">
        <table class="w-full text-sm">
          <thead>
            <tr class="text-gray-400 text-left border-b border-gray-800">
              <th class="px-4 py-3 font-medium">#</th>
              <th class="px-4 py-3 font-medium">账号</th>
              <th class="px-4 py-3 font-medium">密码</th>
              <th class="px-4 py-3 font-medium">来源</th>
              <th class="px-4 py-3 font-medium">Codex</th>
              <th class="px-4 py-3 font-medium">最近注册</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="(acc, index) in accounts"
              :key="acc.email"
              class="border-b border-gray-800/50 hover:bg-gray-800/30 transition"
            >
              <td class="px-4 py-3 text-gray-500">{{ index + 1 }}</td>
              <td class="px-4 py-3 font-mono text-xs text-gray-200">{{ acc.email }}</td>
              <td class="px-4 py-3 font-mono text-xs text-white">{{ acc.password || '-' }}</td>
              <td class="px-4 py-3 text-gray-300">{{ sourceLabel(acc.source) }}</td>
              <td class="px-4 py-3">
                <span
                  class="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-xs font-medium"
                  :class="acc.auth_file ? 'bg-cyan-500/10 text-cyan-400' : 'bg-gray-500/10 text-gray-400'"
                >
                  <span class="w-1.5 h-1.5 rounded-full" :class="acc.auth_file ? 'bg-cyan-400' : 'bg-gray-400'"></span>
                  {{ acc.auth_file ? '已登录' : '未登录' }}
                </span>
              </td>
              <td class="px-4 py-3 text-gray-400 text-xs">{{ formatTime(acc.last_registered_at || acc.created_at) }}</td>
            </tr>
            <tr v-if="!loading && !accounts.length">
              <td colspan="6" class="px-4 py-10 text-center text-sm text-gray-500">暂无 GPT 账号记录</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { api } from '../api.js'

const accounts = ref([])
const loading = ref(false)
const exporting = ref(false)
const message = ref('')
const messageClass = ref('')

const passwordCount = computed(() => accounts.value.filter(acc => !!acc.password).length)
const authCount = computed(() => accounts.value.filter(acc => !!acc.auth_file).length)

function sourceLabel(source) {
  return {
    direct_register: '自动注册',
    manual_oauth: '手动 OAuth',
  }[source] || (source || '-')
}

function formatTime(ts) {
  if (!ts) return '-'
  const date = new Date(ts * 1000)
  if (Number.isNaN(date.getTime())) return '-'
  return `${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')} ${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`
}

function setMessage(text, type = 'ok') {
  message.value = text
  messageClass.value = type === 'ok'
    ? 'bg-green-500/10 text-green-400 border-green-500/20'
    : 'bg-red-500/10 text-red-400 border-red-500/20'
}

async function loadAccounts() {
  loading.value = true
  try {
    accounts.value = await api.getGptAccounts()
  } catch (e) {
    setMessage(e.message, 'error')
  } finally {
    loading.value = false
  }
}

async function downloadExport() {
  exporting.value = true
  try {
    const result = await api.exportGptAccounts()
    const blob = new Blob([result.content || ''], { type: 'text/plain;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = result.filename || 'gpt-accounts.txt'
    link.click()
    URL.revokeObjectURL(url)
    setMessage(`已导出 ${result.count || 0} 个 GPT 账号`)
  } catch (e) {
    setMessage(e.message, 'error')
  } finally {
    exporting.value = false
  }
}

onMounted(() => {
  loadAccounts()
})
</script>
