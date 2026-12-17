
const CACHE_PREFIX = 'gdjl-mobile-h5-'
const CACHE_NAME = CACHE_PREFIX + 'b7667cd5e89e20f1'
const PRECACHE_URLS = ["/mobile/","/mobile/index.html","/mobile/manifest.json","/mobile/icons/icon-192.svg","/mobile/icons/icon-512.svg","/mobile/assets/AcceptanceGuide-BxM97V3v.js","/mobile/assets/AcceptanceGuide-DN_BwmkE.css","/mobile/assets/Agent-BotgCsjJ.js","/mobile/assets/Agent-DsqVMN27.css","/mobile/assets/DefaultLayout-CQoDd0_V.js","/mobile/assets/DefaultLayout-DufgpapJ.css","/mobile/assets/DocumentCreate-D27HIEmI.js","/mobile/assets/DocumentCreate-GDBGhwm-.css","/mobile/assets/DocumentDetail-DXuer5qQ.css","/mobile/assets/DocumentDetail-v4nJPMId.js","/mobile/assets/DocumentList-CwdHdQpi.js","/mobile/assets/ForcePassword-22Wh8pAY.css","/mobile/assets/ForcePassword-42z3orkh.js","/mobile/assets/ForgotPassword-CUTInPHg.js","/mobile/assets/ForgotPassword-D7xXEV0n.css","/mobile/assets/HazardDetail-D3RghmlK.css","/mobile/assets/HazardDetail-RbUAnExI.js","/mobile/assets/HazardList-Jv6dIKqB.js","/mobile/assets/Home-BjlyuH9v.css","/mobile/assets/Home-Cesnxa3W.js","/mobile/assets/ImageCapture-CSga4voi.css","/mobile/assets/ImageCapture-ChN_BHQg.js","/mobile/assets/ImageList-BHDc-LhW.js","/mobile/assets/ImageList-ztXoDVge.css","/mobile/assets/InspectionDetail-CH2W47vE.js","/mobile/assets/InspectionDetail-D5fs03G2.css","/mobile/assets/InspectionList-CPDOG785.css","/mobile/assets/InspectionList-DqPSief9.js","/mobile/assets/InspectionStart-DV2wo9ML.css","/mobile/assets/InspectionStart-DpJJGo5T.js","/mobile/assets/KnowledgeSearch-B88yq4Lr.css","/mobile/assets/KnowledgeSearch-iwCtkv6f.js","/mobile/assets/LedgerDetail-80e_RTfL.css","/mobile/assets/LedgerDetail-DtV5xCwI.js","/mobile/assets/LedgerList-BLI5hMA8.css","/mobile/assets/LedgerList-U2uIiImS.js","/mobile/assets/Login-9ZkNNCrZ.js","/mobile/assets/Login-Bs2wElCi.css","/mobile/assets/Notifications-Dz3WaGet.css","/mobile/assets/Notifications-rRzx76t6.js","/mobile/assets/Profile-B7Vdsamr.js","/mobile/assets/Profile-DEwNssmd.css","/mobile/assets/Register-C48Ae6dM.css","/mobile/assets/Register-Y1ETX73c.js","/mobile/assets/TaskDetail-BvR1sgzv.js","/mobile/assets/TaskDetail-Cp0IEVMI.css","/mobile/assets/TaskList-CFvNHkAQ.css","/mobile/assets/TaskList-DyZ9XN5e.js","/mobile/assets/WorkRecordCreate-BU8PsxQb.js","/mobile/assets/WorkRecordCreate-C82KapvI.css","/mobile/assets/WorkRecordDetail-BH3JcJtB.css","/mobile/assets/WorkRecordDetail-CJW-sJtt.js","/mobile/assets/WorkRecordList-BJdC02uN.js","/mobile/assets/WorkRecordList-BSpF1Ro9.css","/mobile/assets/format-VhN1q7rD.js","/mobile/assets/haptic-CEiuAJ2c.js","/mobile/assets/index-B1vNIoP5.js","/mobile/assets/index-B4wmwnXg.css","/mobile/assets/index-B5COpqMx.css","/mobile/assets/index-B5t-luGu.js","/mobile/assets/index-B6T51wDm.css","/mobile/assets/index-B7Anyui2.css","/mobile/assets/index-BK94yxQ0.css","/mobile/assets/index-Bl2YSPiJ.js","/mobile/assets/index-BzrbYvYM.css","/mobile/assets/index-C9OPLXKi.css","/mobile/assets/index-CCjFVJ_3.js","/mobile/assets/index-CSXQS9uc.js","/mobile/assets/index-CUlHYqo-.js","/mobile/assets/index-C_c56t6o.css","/mobile/assets/index-CjAwa605.css","/mobile/assets/index-Ck4FUjXP.js","/mobile/assets/index-CmemF0xM.css","/mobile/assets/index-Cr9FdApc.js","/mobile/assets/index-CuxF09mD.css","/mobile/assets/index-CzXXK3_u.js","/mobile/assets/index-D-A-V2Q_.css","/mobile/assets/index-D7Vbqvgd.js","/mobile/assets/index-DCvfypF6.js","/mobile/assets/index-DGnB79RJ.css","/mobile/assets/index-DMUIn7P2.js","/mobile/assets/index-DX4tk93E.js","/mobile/assets/index-D_8vhTzU.js","/mobile/assets/index-DbCjY-4u.js","/mobile/assets/index-DlNFuQ4l.css","/mobile/assets/index-Dsa9L2Tt.js","/mobile/assets/index-Dv-04oeB.css","/mobile/assets/index-DxD3z1V7.css","/mobile/assets/index-Dzdet8la.js","/mobile/assets/index-JGmO16DQ.js","/mobile/assets/index-MA5Ray2J.css","/mobile/assets/index-TlSNdJro.css","/mobile/assets/index-W1INwVKf.css","/mobile/assets/index-g3liu6Q1.css","/mobile/assets/index-iyi8d43w.js","/mobile/assets/index-p_Y1ee2a.css","/mobile/assets/index-sKgZjszW.js","/mobile/assets/index-tK-Q9NMd.js","/mobile/assets/permission-CHAGGgja.js","/mobile/assets/vant-DB4P4kma.js","/mobile/assets/vendor-MQ0Cojjw.js"]
const NEVER_CACHE_PREFIXES = ['/api/', '/uploads/', '/exports/']

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE_NAME).then((cache) => cache.addAll(PRECACHE_URLS)))
  self.skipWaiting()
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys.filter((key) => key.startsWith(CACHE_PREFIX) && key !== CACHE_NAME)
          .map((key) => caches.delete(key))
      ))
      .then(() => self.clients.claim())
  )
})

self.addEventListener('fetch', (event) => {
  const request = event.request
  const url = new URL(request.url)
  if (
    request.method !== 'GET' ||
    url.origin !== self.location.origin ||
    NEVER_CACHE_PREFIXES.some((prefix) => url.pathname.startsWith(prefix))
  ) {
    return
  }

  if (request.mode === 'navigate') {
    event.respondWith(
      fetch(request).catch(() => caches.match('/mobile/index.html'))
    )
    return
  }

  event.respondWith(
    caches.match(request).then((cached) => cached || fetch(request).then((response) => {
      if (response.ok && response.type === 'basic') {
        const copy = response.clone()
        caches.open(CACHE_NAME).then((cache) => cache.put(request, copy))
      }
      return response
    }))
  )
})
