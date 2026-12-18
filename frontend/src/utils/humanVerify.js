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
 * 2026-12-18 晚间生产事故后的加固（老板反馈「部分打手加载不出验证码」）：
 * - 原来是在点「接手订单」那一刻才懒加载 hv.js（337KB）；抢单高峰同一秒
 *   大量请求同时去厂商 CDN 拉脚本，个别浏览器/网络下挂住或失败。
 * - `loadScript()` 原先没有超时：脚本请求挂住时 Promise 永不 settle，按钮
 *   卡在「验证中…」，连弹层 120s 超时都不会触发。
 * - 现在：① 详情页加载后 `preloadHumanVerify()` 提前拉脚本（仅第三方档）；
 *   ② 脚本加载 8 秒超时，超时/失败会清掉缓存 Promise 允许重试；
 *   ③ **不自动降级**（2026-12-18 老板定稿）：后台开了第三方档，所有接单都必须
 *   过第三方验证；加载失败只提示「稍后重试」，是否切图形码由管理员后台决定。
 *
 * 注意：`APP_ID` 是公开标识（厂商明确允许写在网页里），不是密钥；它必须与
 * 服务器 .env 的 HUMAN_VERIFY_APP_ID 保持一致，否则服务端核验会失败。
 */

const SCRIPT_SRC = 'https://hv-api.captcha.1yidc.com/hv/v1/hv.js'
const APP_ID = 'hv37310283895095bb'
// 用户可能一直不操作弹层：给一个上限，避免按钮永久「验证中」
const SHOW_TIMEOUT_MS = 120000
// 脚本加载超时：挂住/被拦住的网络请求不能无限等待（事故根因之一）
const SCRIPT_LOAD_TIMEOUT_MS = 8000

let scriptPromise = null
let activeRequest = null

function hvError(code, message) {
  const error = new Error(message)
  error.code = code
  return error
}

/**
 * 加载厂商脚本（带超时）。失败/超时后会清空 scriptPromise，允许后续重试。
 */
function loadScript() {
  if (typeof window !== 'undefined' && window.HumanVerify) return Promise.resolve()
  if (scriptPromise) return scriptPromise
  if (typeof document === 'undefined') {
    return Promise.reject(hvError('sdk_unavailable', '当前环境无法加载人机验证'))
  }
  scriptPromise = new Promise((resolve, reject) => {
    let settled = false
    const script = document.createElement('script')
    script.src = SCRIPT_SRC
    script.async = true
    const timer = window.setTimeout(() => {
      if (settled) return
      settled = true
      scriptPromise = null
      // 移除挂住的 script 标签，避免异常脚本残留影响下一次加载
      if (script.parentNode) script.parentNode.removeChild(script)
      reject(hvError('sdk_timeout', '人机验证加载超时，请稍后重试'))
    }, SCRIPT_LOAD_TIMEOUT_MS)
    const cleanup = () => {
      window.clearTimeout(timer)
    }
    script.onload = () => {
      if (settled) return
      settled = true
      cleanup()
      if (window.HumanVerify) resolve()
      else {
        scriptPromise = null
        reject(hvError('sdk_missing', '人机验证组件不可用'))
      }
    }
    script.onerror = () => {
      if (settled) return
      settled = true
      cleanup()
      scriptPromise = null
      reject(hvError('sdk_load_failed', '人机验证组件加载失败，请稍后重试'))
    }
    document.head.appendChild(script)
  })
  return scriptPromise
}

/**
 * 预加载 hv.js（详情页加载后调用，仅第三方档）。失败不抛错——真正要弹
 * 验证框时会再次尝试，仍失败则提示用户稍后重试（不降级）。
 */
export function preloadHumanVerify() {
  return loadScript().catch(() => {})
}

/** 当前第三方 SDK 是否已经就绪。 */
export function isHumanVerifyReady() {
  return typeof window !== 'undefined' && Boolean(window.HumanVerify)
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
 * 失败 reject 一个带 `code` 的 Error（sdk_timeout / sdk_load_failed / vendor_error / timeout / cancelled）。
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
