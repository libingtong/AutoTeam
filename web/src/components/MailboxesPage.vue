<template>
  <div class="space-y-6">
    <div class="flex flex-col gap-3 lg:flex-row lg:items-end lg:justify-between">
      <div>
        <h2 class="text-xl font-bold text-white mb-2">邮箱管理</h2>
        <p class="text-sm text-gray-400">管理 Outlook 邮箱账号、密码、ID、OAuth Token，支持导入、验证和手动提码。</p>
      </div>
      <button
        @click="loadMailboxes"
        :disabled="loading"
        class="px-4 py-2 bg-gray-800 hover:bg-gray-700 text-sm text-gray-200 rounded-lg border border-gray-700 transition disabled:opacity-50"
      >
        {{ loading ? '刷新中...' : '刷新邮箱列表' }}
      </button>
    </div>

    <div v-if="message" class="px-4 py-3 rounded-lg text-sm border" :class="messageClass">
      {{ message }}
    </div>

    <section class="bg-gray-900 border border-gray-800 rounded-xl p-5 space-y-4">
      <div class="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h3 class="text-lg font-semibold text-white">批量导入</h3>
          <p class="text-sm text-gray-400 mt-1">支持粘贴文本或上传 `.txt`。格式：`邮箱----密码----ID----OAuthToken`。</p>
        </div>
        <div class="flex flex-col gap-3 sm:flex-row">
          <input
            v-model.trim="importForm.tenant_id"
            type="text"
            placeholder="Tenant，默认 common"
            class="px-3 py-2 bg-gray-800 border border-gray-700 rounded-lg text-sm text-white focus:outline-none focus:border-blue-500"
          />
          <label class="px-3 py-2 bg-gray-800 hover:bg-gray-700 border border-gray-700 rounded-lg text-sm text-gray-200 cursor-pointer transition">
            上传 txt
            <input type="file" accept=".txt,text/plain" class="hidden" @change="onFilePicked" />
          </label>
        </div>
      </div>

      <textarea
        v-model="importForm.content"
        rows="8"
        spellcheck="false"
        placeholder="TimothyPrice9396@outlook.com----password----client-id----oauth-refresh-token"
        class="w-full px-3 py-2 bg-gray-800 border border-gray-700 rounded-lg text-sm text-white font-mono focus:outline-none focus:border-blue-500"
      />

      <div class="flex flex-wrap gap-3">
        <button
          @click="previewImport"
          :disabled="previewLoading || !importForm.content.trim()"
          class="px-4 py-2 bg-blue-600 hover:bg-blue-500 text-white text-sm rounded-lg transition disabled:opacity-50"
        >
          {{ previewLoading ? '解析中...' : '预览导入' }}
        </button>
        <button
          @click="clearImport"
          class="px-4 py-2 bg-gray-800 hover:bg-gray-700 text-sm text-gray-200 rounded-lg border border-gray-700 transition"
        >
          清空输入
        </button>
      </div>

      <div v-if="preview" class="border-t border-gray-800 pt-4 space-y-4">
        <div class="flex flex-wrap gap-3 text-sm text-gray-300">
          <span>有效 {{ preview.valid_count }}</span>
          <span>无效 {{ preview.invalid_count }}</span>
          <span>重复 {{ preview.duplicates_in_input.length }}</span>
        </div>

        <label class="inline-flex items-center gap-2 text-sm text-gray-300">
          <input v-model="overwriteExisting" type="checkbox" class="rounded border-gray-600 bg-gray-800 text-blue-500 focus:ring-blue-500" />
          覆盖已存在邮箱
        </label>

        <div v-if="preview.mailboxes.length" class="overflow-x-auto">
          <table class="min-w-full text-sm">
            <thead class="text-left text-gray-400">
              <tr class="border-b border-gray-800">
                <th class="py-2 pr-4">邮箱</th>
                <th class="py-2 pr-4">ID</th>
                <th class="py-2 pr-4">密码</th>
                <th class="py-2 pr-4">Token</th>
                <th class="py-2 pr-4">状态</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in preview.mailboxes" :key="item.email" class="border-b border-gray-800/60 text-gray-200">
                <td class="py-2 pr-4 font-mono">{{ item.email }}</td>
                <td class="py-2 pr-4 font-mono">{{ item.client_id }}</td>
                <td class="py-2 pr-4 font-mono">{{ item.masked_password }}</td>
                <td class="py-2 pr-4 font-mono">{{ item.masked_oauth_token }}</td>
                <td class="py-2 pr-4">
                  <span v-if="item.exists" class="text-amber-300">已存在</span>
                  <span v-else class="text-emerald-300">新建</span>
                  <span v-if="item.duplicate_in_input" class="ml-2 text-rose-300">批次重复</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div v-if="preview.invalid_lines.length" class="space-y-2">
          <div class="text-sm font-medium text-rose-300">无效行</div>
          <div v-for="item in preview.invalid_lines" :key="item.line_number" class="text-xs text-rose-200 bg-rose-500/10 border border-rose-500/20 rounded-lg px-3 py-2">
            第 {{ item.line_number }} 行：{{ item.reason }}
          </div>
        </div>

        <button
          @click="commitImport"
          :disabled="commitLoading || !preview.mailboxes.length"
          class="px-4 py-2 bg-emerald-600 hover:bg-emerald-500 text-white text-sm rounded-lg transition disabled:opacity-50"
        >
          {{ commitLoading ? '导入中...' : '确认导入' }}
        </button>
      </div>
    </section>

    <section class="grid gap-6 xl:grid-cols-[minmax(0,1.1fr)_minmax(360px,0.9fr)]">
      <div class="bg-gray-900 border border-gray-800 rounded-xl p-5 space-y-4">
        <div class="flex items-center justify-between">
          <h3 class="text-lg font-semibold text-white">邮箱列表</h3>
          <div class="text-sm text-gray-400">{{ mailboxes.length }} 个邮箱</div>
        </div>

        <div class="overflow-x-auto">
          <table class="min-w-full text-sm">
            <thead class="text-left text-gray-400">
              <tr class="border-b border-gray-800">
                <th class="py-2 pr-4">邮箱</th>
                <th class="py-2 pr-4">状态</th>
                <th class="py-2 pr-4">最近验证</th>
                <th class="py-2 pr-4">最近验证码</th>
                <th class="py-2 pr-4">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="item in mailboxes"
                :key="item.email"
                class="border-b border-gray-800/60 text-gray-200"
              >
                <td class="py-3 pr-4">
                  <div class="font-mono">{{ item.email }}</div>
                  <div class="text-xs text-gray-500 font-mono">{{ item.client_id || '-' }}</div>
                </td>
                <td class="py-3 pr-4">
                  <span :class="statusClass(item.status)">{{ item.status || 'unverified' }}</span>
                </td>
                <td class="py-3 pr-4 text-gray-400">{{ formatTime(item.last_checked_at) }}</td>
                <td class="py-3 pr-4 font-mono">{{ item.last_code || '-' }}</td>
                <td class="py-3 pr-4">
                  <div class="flex flex-wrap gap-2">
                    <button @click="selectMailbox(item.email)" class="px-3 py-1.5 bg-gray-800 hover:bg-gray-700 border border-gray-700 rounded-lg text-xs transition">查看</button>
                    <button @click="validateMailbox(item.email)" :disabled="loadingByEmail[item.email]" class="px-3 py-1.5 bg-blue-600 hover:bg-blue-500 text-white rounded-lg text-xs transition disabled:opacity-50">验证</button>
                    <button @click="quickExtract(item.email)" :disabled="loadingByEmail[item.email]" class="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-500 text-white rounded-lg text-xs transition disabled:opacity-50">提码</button>
                    <button @click="removeMailbox(item.email)" :disabled="loadingByEmail[item.email]" class="px-3 py-1.5 bg-rose-700 hover:bg-rose-600 text-white rounded-lg text-xs transition disabled:opacity-50">删除</button>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="bg-gray-900 border border-gray-800 rounded-xl p-5 space-y-4">
        <div class="flex items-center justify-between">
          <h3 class="text-lg font-semibold text-white">邮箱详情</h3>
          <button
            @click="prepareNewMailbox"
            class="px-3 py-1.5 bg-gray-800 hover:bg-gray-700 border border-gray-700 rounded-lg text-sm text-gray-200 transition"
          >
            新建
          </button>
        </div>

        <div v-if="!selectedForm" class="text-sm text-gray-500">选择左侧邮箱，或点击“新建”。</div>

        <div v-else class="space-y-4">
          <input v-model.trim="selectedForm.email" type="email" placeholder="邮箱" class="w-full px-3 py-2 bg-gray-800 border border-gray-700 rounded-lg text-sm text-white focus:outline-none focus:border-blue-500" />
          <input v-model="selectedForm.password" type="text" placeholder="密码" class="w-full px-3 py-2 bg-gray-800 border border-gray-700 rounded-lg text-sm text-white font-mono focus:outline-none focus:border-blue-500" />
          <input v-model.trim="selectedForm.client_id" type="text" placeholder="ID / Client ID" class="w-full px-3 py-2 bg-gray-800 border border-gray-700 rounded-lg text-sm text-white font-mono focus:outline-none focus:border-blue-500" />
          <input v-model.trim="selectedForm.tenant_id" type="text" placeholder="Tenant，默认 common" class="w-full px-3 py-2 bg-gray-800 border border-gray-700 rounded-lg text-sm text-white font-mono focus:outline-none focus:border-blue-500" />
          <textarea v-model.trim="selectedForm.oauth_token" rows="6" spellcheck="false" placeholder="OAuth Refresh Token" class="w-full px-3 py-2 bg-gray-800 border border-gray-700 rounded-lg text-sm text-white font-mono focus:outline-none focus:border-blue-500" />
          <textarea v-model.trim="selectedForm.client_secret" rows="2" spellcheck="false" placeholder="Client Secret（可选）" class="w-full px-3 py-2 bg-gray-800 border border-gray-700 rounded-lg text-sm text-white font-mono focus:outline-none focus:border-blue-500" />

          <div class="grid gap-3 sm:grid-cols-2">
            <div class="bg-gray-800/60 rounded-lg p-3">
              <div class="text-xs text-gray-500 mb-1">最近验证</div>
              <div class="text-sm text-gray-200">{{ formatTime(selectedForm.last_checked_at) }}</div>
            </div>
            <div class="bg-gray-800/60 rounded-lg p-3">
              <div class="text-xs text-gray-500 mb-1">最近验证码</div>
              <div class="text-sm text-gray-200 font-mono">{{ selectedForm.last_code || '-' }}</div>
            </div>
          </div>

          <div v-if="selectedForm.last_error" class="text-xs text-rose-200 bg-rose-500/10 border border-rose-500/20 rounded-lg px-3 py-2">
            {{ selectedForm.last_error }}
          </div>

          <div class="space-y-3 border-t border-gray-800 pt-4">
            <div class="text-sm font-medium text-white">手动提取验证码</div>
            <div class="grid gap-3 sm:grid-cols-2">
              <input v-model.trim="extractForm.sender_keyword" type="text" placeholder="发件人关键字，默认 openai" class="w-full px-3 py-2 bg-gray-800 border border-gray-700 rounded-lg text-sm text-white focus:outline-none focus:border-blue-500" />
              <input v-model.trim="extractForm.subject_keyword" type="text" placeholder="主题关键字（可选）" class="w-full px-3 py-2 bg-gray-800 border border-gray-700 rounded-lg text-sm text-white focus:outline-none focus:border-blue-500" />
            </div>
            <input v-model.number="extractForm.within_minutes" type="number" min="1" placeholder="最近多少分钟" class="w-full px-3 py-2 bg-gray-800 border border-gray-700 rounded-lg text-sm text-white focus:outline-none focus:border-blue-500" />
          </div>

          <div class="flex flex-wrap gap-3">
            <button @click="saveSelectedMailbox" :disabled="savingSelected" class="px-4 py-2 bg-blue-600 hover:bg-blue-500 text-white text-sm rounded-lg transition disabled:opacity-50">
              {{ savingSelected ? '保存中...' : '保存' }}
            </button>
            <button @click="validateMailbox(selectedForm.email)" :disabled="!selectedForm.email || loadingByEmail[selectedForm.email]" class="px-4 py-2 bg-emerald-600 hover:bg-emerald-500 text-white text-sm rounded-lg transition disabled:opacity-50">验证</button>
            <button @click="extractCode(selectedForm.email)" :disabled="!selectedForm.email || loadingByEmail[selectedForm.email]" class="px-4 py-2 bg-violet-600 hover:bg-violet-500 text-white text-sm rounded-lg transition disabled:opacity-50">提取验证码</button>
          </div>
        </div>
      </div>
    </section>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { api } from '../api.js'

const mailboxes = ref([])
const loading = ref(false)
const previewLoading = ref(false)
const commitLoading = ref(false)
const savingSelected = ref(false)
const loadingByEmail = ref({})
const preview = ref(null)
const overwriteExisting = ref(false)
const selectedForm = ref(null)
const message = ref('')
const messageClass = ref('')

const importForm = ref({
  content: '',
  provider: 'outlook',
  tenant_id: 'common',
})

const extractForm = ref({
  sender_keyword: 'openai',
  subject_keyword: '',
  within_minutes: 15,
  max_messages: 15,
})

function setMessage(text, type = 'success') {
  message.value = text
  messageClass.value =
    type === 'error'
      ? 'bg-red-500/10 text-red-400 border-red-500/20'
      : 'bg-green-500/10 text-green-400 border-green-500/20'
}

function formatTime(ts) {
  if (!ts) return '-'
  const value = new Date(ts * 1000)
  if (Number.isNaN(value.getTime())) return '-'
  return value.toLocaleString()
}

function statusClass(status) {
  if (status === 'valid') return 'text-emerald-300'
  if (status === 'invalid') return 'text-rose-300'
  return 'text-gray-400'
}

async function loadMailboxes() {
  loading.value = true
  try {
    mailboxes.value = await api.getMailboxes()
  } catch (e) {
    setMessage(e.message, 'error')
  } finally {
    loading.value = false
  }
}

function clearImport() {
  importForm.value.content = ''
  preview.value = null
}

async function onFilePicked(event) {
  const file = event.target.files?.[0]
  if (!file) return
  importForm.value.content = await file.text()
  preview.value = null
}

async function previewImport() {
  previewLoading.value = true
  try {
    preview.value = await api.previewMailboxImport(importForm.value)
    setMessage('导入预览已生成')
  } catch (e) {
    setMessage(e.message, 'error')
  } finally {
    previewLoading.value = false
  }
}

async function commitImport() {
  commitLoading.value = true
  try {
    const result = await api.commitMailboxImport({
      ...importForm.value,
      overwrite_existing: overwriteExisting.value,
    })
    setMessage(result.message)
    preview.value = null
    await loadMailboxes()
  } catch (e) {
    setMessage(e.message, 'error')
  } finally {
    commitLoading.value = false
  }
}

async function selectMailbox(email) {
  try {
    const mailbox = await api.getMailbox(email)
    selectedForm.value = { ...mailbox, _original_email: mailbox.email }
  } catch (e) {
    setMessage(e.message, 'error')
  }
}

function prepareNewMailbox() {
  selectedForm.value = {
    _original_email: '',
    email: '',
    provider: 'outlook',
    password: '',
    client_id: '',
    oauth_token: '',
    tenant_id: 'common',
    client_secret: '',
    status: 'unverified',
    last_checked_at: null,
    last_code: '',
    last_error: '',
  }
}

async function saveSelectedMailbox() {
  if (!selectedForm.value) return
  savingSelected.value = true
  try {
    const originalEmail = selectedForm.value._original_email
    const payload = { ...selectedForm.value }
    delete payload._original_email
    const result = originalEmail
      ? await api.updateMailbox(originalEmail, payload)
      : await api.createMailbox(payload)

    if (result.mailbox) {
      selectedForm.value = { ...result.mailbox, _original_email: result.mailbox.email }
    }
    setMessage(result.message || '邮箱已保存')
    await loadMailboxes()
  } catch (e) {
    setMessage(e.message, 'error')
  } finally {
    savingSelected.value = false
  }
}

async function validateMailbox(email) {
  if (!email) return
  loadingByEmail.value[email] = true
  try {
    const result = await api.validateMailbox(email)
    setMessage(result.message)
    if (selectedForm.value?.email === email) {
      const mailbox = await api.getMailbox(email)
      selectedForm.value = { ...mailbox, _original_email: mailbox.email }
    }
    await loadMailboxes()
  } catch (e) {
    setMessage(e.message, 'error')
    if (selectedForm.value?.email === email) {
      const mailbox = await api.getMailbox(email)
      selectedForm.value = { ...mailbox, _original_email: mailbox.email }
    }
    await loadMailboxes()
  } finally {
    loadingByEmail.value[email] = false
  }
}

async function extractCode(email) {
  if (!email) return
  loadingByEmail.value[email] = true
  try {
    const result = await api.extractMailboxCode(email, extractForm.value)
    setMessage(`提取成功：${result.code}`)
    if (selectedForm.value?.email === email) {
      const mailbox = await api.getMailbox(email)
      selectedForm.value = { ...mailbox, _original_email: mailbox.email }
    }
    await loadMailboxes()
  } catch (e) {
    setMessage(e.message, 'error')
    if (selectedForm.value?.email === email) {
      const mailbox = await api.getMailbox(email)
      selectedForm.value = { ...mailbox, _original_email: mailbox.email }
    }
    await loadMailboxes()
  } finally {
    loadingByEmail.value[email] = false
  }
}

async function quickExtract(email) {
  await extractCode(email)
}

async function removeMailbox(email) {
  if (!email || !window.confirm(`确认删除邮箱 ${email} 吗？`)) return
  loadingByEmail.value[email] = true
  try {
    const result = await api.deleteMailbox(email)
    if (selectedForm.value?.email === email) {
      selectedForm.value = null
    }
    setMessage(result.message)
    await loadMailboxes()
  } catch (e) {
    setMessage(e.message, 'error')
  } finally {
    loadingByEmail.value[email] = false
  }
}

onMounted(() => {
  loadMailboxes()
})
</script>
