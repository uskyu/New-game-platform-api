/**
 * 第三方人机验证（壹云 hv）前端封装 —— 只在「接单」链路使用。
 *
 * 协议（2026-12-17 实测）：
 * 1. 动态加载厂商脚本 hv.js，挂载全局 `HumanVerify`；
 * 2. `HumanVerify.create({ appId, mode: 'popup', onSuccess, onError })` 得到实例；
 * 3. `hv.show()` 在页面内渲染 Shadow DOM 弹层（不是新窗口）；
 * 4. 通过后 `onSuccess(ticket)` 拿到一次性票据，随接单请求提交；
 * 5. 票据由服务端交给厂商核验（密钥只存在服务端，前端永远拿不到）。
 *
 * 注意：`APP_ID` 是公开标识（厂商明确允许写在网页里），不是密钥；它必须与
 * 服务器 .env 的 HUMAN_VERIFY_APP_ID 保持一致，否则服务端核验会失败。
 */

const SCRIPT_SRC = 'https://hv-api.captcha.1yidc.com/hv/v1/hv.js'
const APP_ID = 'hv37310283895095bb'
// 用户可能一直不操作弹层：给一个上限，避免按钮永久「验证中」
const SHOW_TIMEOUT_MS = 120000

let scriptPromise = null
let activeRequest = null

function hvError(code, message) {
  const error = new Error(message)
  error.code = code
  return error
}

function loadScript() {
  if (typeof window !== 'undefined' && window.HumanVerify) return Promise.resolve()
  if (scriptPromise) return scriptPromise
  scriptPromise = new Promise((resolve, reject) => {
    if (typeof document === 'undefined') {
      reject(hvError('sdk_unavailable', '当前环境无法加载人机验证'))
      return
    }
    const script = document.createElement('script')
    script.src = SCRIPT_SRC
    script.async = true
    script.onload = () => {
      if (window.HumanVerify) resolve()
      else reject(hvError('sdk_missing', '人机验证组件不可用'))
    }
    script.onerror = () => {
      scriptPromise = null
      reject(hvError('sdk_load_failed', '人机验证组件加载失败，请稍后重试'))
    }
    document.head.appendChild(script)
  })
  return scriptPromise
}

/**
 * 打开验证弹层期间锁住页面滚动，并在关闭后回到原位置。
 *
 * 2026-12-18 老板反馈：部分浏览器（尤其手机 WebView / 内置浏览器）在验证框
 * 弹出时「整个网页会移动」。原因有两类：a) 弹层出现/消失时页面滚动条宽度
 * 变化，桌面端会左右抽动；b) 移动端 WebView 会把页面滚到弹层锚点，关闭后
 * 停在别处。这里统一处理：隐藏滚动条并补 padding（不抽动）、锁住滚动，
 * 关闭时恢复原 scrollY 与样式。
 */
function lockPageScrollForOverlay() {
  if (typeof document === 'undefined') return () => {}
  const body = document.body
  const scrollY = window.scrollY || window.pageYOffset || 0
  const scrollbarWidth = window.innerWidth - document.documentElement.clientWidth
  const prevOverflow = body.style.overflow
  const prevPaddingRight = body.style.paddingRight

  body.style.overflow = 'hidden'
  if (scrollbarWidth > 0) {
    const current = parseFloat(window.getComputedStyle(body).paddingRight) || 0
    body.style.paddingRight = `${current + scrollbarWidth}px`
  }

  return () => {
    body.style.overflow = prevOverflow
    body.style.paddingRight = prevPaddingRight
    try {
      window.scrollTo(0, scrollY)
    } catch (err) {
      // 个别 WebView 不支持 scrollTo，忽略即可
    }
  }
}

/**
 * 弹一次人机验证，成功 resolve 票据字符串。
 * 失败 reject 一个带 `code` 的 Error（sdk_load_failed / vendor_error / timeout）。
 * 并发调用复用同一个进行中的请求，不会叠出两个弹层。
 */
export async function requestHumanVerifyTicket() {
  if (activeRequest) return activeRequest
  activeRequest = (async () => {
    await loadScript()
    return new Promise((resolve, reject) => {
      let settled = false
      let instance = null
      // SDK 点「X」关闭时**不触发任何回调**（2026-12-18 实测）：不主动探测的话
      // 这个等待会一直挂到 120 秒超时，activeRequest 不释放，用户再点接单就
      // 永远弹不出验证框。这里轮询 hv-root：先看到它可见、之后变隐藏/移除，
      // 判定为「用户取消」并立即释放，下一次点击可以重新弹。
      let seenVisible = false
      const watcher = window.setInterval(() => {
        if (settled) return
        const root = document.querySelector('hv-root')
        if (!root) {
          if (seenVisible) finish(hvError('cancelled', '已取消人机验证'))
          return
        }
        const hidden = root.hasAttribute('hidden')
          || window.getComputedStyle(root).display === 'none'
        if (!hidden) {
          seenVisible = true
          return
        }
        if (seenVisible) finish(hvError('cancelled', '已取消人机验证'))
      }, 400)

      const timer = setTimeout(() => {
        finish(hvError('timeout', '人机验证超时，请重试'))
      }, SHOW_TIMEOUT_MS)

      // 弹层出现前锁滚动，关闭/取消/超时都恢复原位（部分浏览器会整页位移）
      const releaseScroll = lockPageScrollForOverlay()

      function finish(error, ticket) {
        if (settled) return
        settled = true
        window.clearTimeout(timer)
        window.clearInterval(watcher)
        try {
          instance?.destroy?.()
        } catch (err) {
          // 销毁失败不影响结果，下一次会重新 create
        }
        releaseScroll()
        activeRequest = null
        if (error) reject(error)
        else resolve(ticket)
      }

      try {
        instance = window.HumanVerify.create({
          appId: APP_ID,
          mode: 'popup',
          onSuccess: (ticket) => finish(null, String(ticket || '')),
          onError: () => finish(hvError('vendor_error', '验证服务暂时不可用，请稍后重试')),
        })
        instance.show()
      } catch (err) {
        finish(hvError('show_failed', '无法启动人机验证，请刷新页面重试'))
      }
    })
  })().catch((err) => {
    activeRequest = null
    throw err
  })
  return activeRequest
}

// 仅供单测/主题切换等场景复位
export function resetHumanVerify() {
  activeRequest = null
  scriptPromise = null
}
