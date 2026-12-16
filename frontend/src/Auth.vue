<script setup lang="ts">
import { ref } from 'vue';
import { Languages, ArrowRight, ShieldCheck } from 'lucide-vue-next';
import { useConsole } from './api';
import logo from '../mark.svg';
const s = useConsole(),
  { t } = s;
const reg = ref(false),
  email = ref(''),
  password = ref(''),
  busy = ref(false),
  notice = ref('');
async function submit() {
  const address = email.value.trim();
  const hint = t('密码须为 8–20 位，英文、数字、特殊符号至少包含两类，区分大小写。', 'Use 8–20 characters with two of letters, digits, and symbols. Case matters.');
  const emailHint = t('请输入有效邮箱，例如 name@example.com。', 'Enter a valid email address, such as name@example.com.');
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(address)) {
    notice.value = emailHint;
    return;
  }
  if (reg.value && (!/^[!-~]{8,20}$/.test(password.value) ||
    [/[a-z]/i, /[0-9]/, /[^a-z0-9]/i].filter((group) => group.test(password.value)).length < 2)) {
    notice.value = hint;
    return;
  }
  if (!password.value) {
    notice.value = t('请输入密码。', 'Enter your password.');
    return;
  }
  busy.value = true;
  notice.value = '';
  try {
    const user = await s.request('/auth/' + (reg.value ? 'register' : 'login'), 'POST', {
      email: address,
      password: password.value,
    });
    password.value = '';
    s.save(user);
  } catch (e) {
    const message = (e as Error).message;
    if (message === 'Invalid email format') notice.value = emailHint;
    else if (message === 'Invalid password format') notice.value = reg.value ? hint : t('请检查密码后重试。', 'Check your password and try again.');
    else if (message === 'Invalid credentials') notice.value = t('邮箱或密码不正确。', 'Incorrect email or password.');
    else if (message === 'Duplicate or conflicting record') notice.value = t('该邮箱已注册，请直接登录。', 'This email is already registered. Sign in instead.');
    else notice.value = message;
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <main class="auth">
    <section class="poster">
      <div class="brand"><img :src="logo" alt="" />AgentProof</div>
      <div class="pitch">
        <div class="eyebrow"><span class="signal"></span> AGENT OBSERVABILITY</div>
        <h1>
          {{ t('每一次执行，', 'Every action,') }}<br />{{ t('都有迹可循。', 'verifiable.') }}
        </h1>
        <p>
          {{
            t(
              '追踪 Agent 调用，核验链上存证，调查执行异常。',
              'Trace agent calls, verify commitments and investigate anomalies.',
            )
          }}
        </p>
      </div>
      <svg viewBox="0 0 560 240" aria-hidden="true" class="circuit">
        <defs>
          <pattern id="dot" width="16" height="16" patternUnits="userSpaceOnUse">
            <circle cx="1" cy="1" r=".9" fill="#94adff" opacity=".32" />
          </pattern>
        </defs>
        <rect width="560" height="240" fill="url(#dot)" />
        <g fill="none" stroke="#6083fe" stroke-width="1.5">
          <path
            v-for="i in 8"
            :key="i"
            :d="
              'M' +
              (i * 64 - 8) +
              ' 206V184Q' +
              (i * 64 - 8) +
              ' 174 ' +
              (i * 64 - 8 + (i % 2 ? 10 : -10)) +
              ' 174h' +
              (i % 2 ? 12 : -12) +
              'q' +
              (i % 2 ? 10 : -10) +
              ' 0 ' +
              (i % 2 ? 10 : -10) +
              ' -10V148'
            "
          />
          <path
            v-for="i in 4"
            :key="'b' + i"
            :d="
              'M' +
              (i * 128 - 40) +
              ' 140V116q0 -10 ' +
              (i % 2 ? 10 : -10) +
              ' -10h' +
              (i % 2 ? 44 : -44) +
              'q' +
              (i % 2 ? 10 : -10) +
              ' 0 ' +
              (i % 2 ? 10 : -10) +
              ' -10V80'
            "
          />
          <path d="M152 80V64Q152 54 162 54H398Q408 54 408 64V80" />
        </g>
        <rect
          v-for="i in 8"
          :key="'r' + i"
          :x="i * 64 - 16"
          y="200"
          width="16"
          height="16"
          rx="4"
          stroke="#80a6ff"
          fill="#213b78"
        />
        <circle v-for="i in 4" :key="'c' + i" :cx="i * 128 - 40" cy="142" r="7" fill="#9cb2ff" />
        <circle v-for="i in 2" :key="'d' + i" :cx="i * 256 - 104" cy="80" r="8" fill="#b5d4ff" />
        <rect x="258" y="32" width="44" height="44" rx="12" fill="#3863f5" />
        <ShieldCheck x="266" y="40" width="28" height="28" />
      </svg>
      <small>AgentProof &nbsp; / &nbsp; Open source · Apache 2.0</small>
    </section>
    <section class="form-pane">
      <button
        class="icon plain absolute top-6 right-6"
        aria-label="Language"
        @click="s.language = t('en', 'zh')"
      >
        <Languages />
      </button>
      <form novalidate @submit.prevent="submit">
        <div class="brand mobile"><img :src="logo" alt="" />AgentProof</div>
        <h2>{{ reg ? t('创建账户', 'Create account') : t('登录控制台', 'Sign in') }}</h2>
        <p class="muted mb-8">
          {{
            reg
              ? t('注册后即可创建第一个项目。', 'Create your first project after registration.')
              : t('使用你的 AgentProof 账户继续。', 'Continue with your AgentProof account.')
          }}
        </p>
        <label
          >{{ t('邮箱', 'Email')
          }}<input
            name="email"
            type="email"
            required
            autocomplete="email"
            v-model="email"
            placeholder="you@company.com"
        /></label>
        <label
          >{{ t('密码', 'Password')
          }}<input
            name="password"
            type="password"
            required
            :autocomplete="reg ? 'new-password' : 'current-password'"
            v-model="password"
            :placeholder="reg ? t('8–20 位，至少两类字符', '8–20 characters, at least two types') : ''"
        /></label>
        <p class="red mb-4" role="alert">{{ notice }}</p>
        <button class="primary w-full" :disabled="busy">
          {{ reg ? t('注册', 'Register') : t('登录', 'Sign in') }} <ArrowRight />
        </button>
        <div class="text-center mt-6">
          {{
            reg ? t('已有账户？', 'Already registered?') : t('还没有账户？', 'New to AgentProof?')
          }}
          <button
            type="button"
            class="link"
            @click="
              reg = !reg;
              notice = '';
            "
          >
            {{ reg ? t('登录', 'Sign in') : t('立即注册', 'Create account') }}
          </button>
        </div>
      </form>
    </section>
  </main>
</template>
