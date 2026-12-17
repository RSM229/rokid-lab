
const CACHE_PREFIX = 'gdjl-mobile-h5-'
const CACHE_NAME = CACHE_PREFIX + '3f111d4dbba4fdb7'
const PRECACHE_URLS = ["/mobile/","/mobile/index.html","/mobile/manifest.json","/mobile/icons/icon-192.svg","/mobile/icons/icon-512.svg","/mobile/assets/AcceptanceGuide-DN_BwmkE.css","/mobile/assets/AcceptanceGuide-DYFBfMzk.js","/mobile/assets/Agent-DsqVMN27.css","/mobile/assets/Agent-T6zPuXpV.js","/mobile/assets/DefaultLayout-DFkcKTzg.js","/mobile/assets/DefaultLayout-DufgpapJ.css","/mobile/assets/DocumentCreate-GDBGhwm-.css","/mobile/assets/DocumentCreate-imaObVXd.js","/mobile/assets/DocumentDetail-CrpB33Jd.js","/mobile/assets/DocumentDetail-DXuer5qQ.css","/mobile/assets/DocumentList-C_H5r-tI.js","/mobile/assets/ForcePassword-22Wh8pAY.css","/mobile/assets/ForcePassword-BUKE-25s.js","/mobile/assets/ForgotPassword-CfBwl3iV.js","/mobile/assets/ForgotPassword-D7xXEV0n.css","/mobile/assets/HazardDetail-D3RghmlK.css","/mobile/assets/HazardDetail-DZNo29ZR.js","/mobile/assets/HazardList-D8hRLsWg.js","/mobile/assets/Home-BjlyuH9v.css","/mobile/assets/Home-Cu69-cRk.js","/mobile/assets/ImageCapture-CSga4voi.css","/mobile/assets/ImageCapture-DSVfaBHH.js","/mobile/assets/ImageList-cpkD21L6.js","/mobile/assets/ImageList-ztXoDVge.css","/mobile/assets/InspectionDetail-BNEeJt8L.js","/mobile/assets/InspectionDetail-D5fs03G2.css","/mobile/assets/InspectionList-CPDOG785.css","/mobile/assets/InspectionList-D_C-dlpk.js","/mobile/assets/InspectionStart-DG1O9fF1.js","/mobile/assets/InspectionStart-DV2wo9ML.css","/mobile/assets/KnowledgeSearch-B88yq4Lr.css","/mobile/assets/KnowledgeSearch-B9PVR1MS.js","/mobile/assets/LedgerDetail-80e_RTfL.css","/mobile/assets/LedgerDetail-ChXmu9Ci.js","/mobile/assets/LedgerList-BLI5hMA8.css","/mobile/assets/LedgerList-CnCtmYzH.js","/mobile/assets/Login-Bs2wElCi.css","/mobile/assets/Login-Xqry2h-s.js","/mobile/assets/Notifications-DMjdrViq.js","/mobile/assets/Notifications-Dz3WaGet.css","/mobile/assets/Profile-C6PhbVHc.js","/mobile/assets/Profile-DEwNssmd.css","/mobile/assets/Register-DCAoE6Cw.js","/mobile/assets/Register-Dc0bB3_a.css","/mobile/assets/TaskDetail-Cp0IEVMI.css","/mobile/assets/TaskDetail-DH-fWitE.js","/mobile/assets/TaskList-3c2wrKyy.js","/mobile/assets/TaskList-CFvNHkAQ.css","/mobile/assets/WorkRecordCreate-BleIDUQF.js","/mobile/assets/WorkRecordCreate-C82KapvI.css","/mobile/assets/WorkRecordDetail-BH3JcJtB.css","/mobile/assets/WorkRecordDetail-D34l30Tv.js","/mobile/assets/WorkRecordList-9AvgyAQk.js","/mobile/assets/WorkRecordList-BSpF1Ro9.css","/mobile/assets/format-VhN1q7rD.js","/mobile/assets/haptic-CEiuAJ2c.js","/mobile/assets/index-B1vNIoP5.js","/mobile/assets/index-B4wmwnXg.css","/mobile/assets/index-B5COpqMx.css","/mobile/assets/index-B5t-luGu.js","/mobile/assets/index-B6T51wDm.css","/mobile/assets/index-B7Anyui2.css","/mobile/assets/index-BK94yxQ0.css","/mobile/assets/index-Bl2YSPiJ.js","/mobile/assets/index-BzrbYvYM.css","/mobile/assets/index-C9OPLXKi.css","/mobile/assets/index-CCjFVJ_3.js","/mobile/assets/index-CSXQS9uc.js","/mobile/assets/index-CUlHYqo-.js","/mobile/assets/index-C_c56t6o.css","/mobile/assets/index-CjAwa605.css","/mobile/assets/index-Ck4FUjXP.js","/mobile/assets/index-CmemF0xM.css","/mobile/assets/index-Cqkt0VGr.js","/mobile/assets/index-Cr9FdApc.js","/mobile/assets/index-CuxF09mD.css","/mobile/assets/index-CzXXK3_u.js","/mobile/assets/index-D-A-V2Q_.css","/mobile/assets/index-D7Vbqvgd.js","/mobile/assets/index-DCvfypF6.js","/mobile/assets/index-DGnB79RJ.css","/mobile/assets/index-DMUIn7P2.js","/mobile/assets/index-DX4tk93E.js","/mobile/assets/index-D_8vhTzU.js","/mobile/assets/index-DbCjY-4u.js","/mobile/assets/index-DlNFuQ4l.css","/mobile/assets/index-Dv-04oeB.css","/mobile/assets/index-DxD3z1V7.css","/mobile/assets/index-Dzdet8la.js","/mobile/assets/index-JGmO16DQ.js","/mobile/assets/index-MA5Ray2J.css","/mobile/assets/index-TlSNdJro.css","/mobile/assets/index-W1INwVKf.css","/mobile/assets/index-g3liu6Q1.css","/mobile/assets/index-iyi8d43w.js","/mobile/assets/index-p_Y1ee2a.css","/mobile/assets/index-sKgZjszW.js","/mobile/assets/index-tK-Q9NMd.js","/mobile/assets/permission-BixYns4R.js","/mobile/assets/vant-DB4P4kma.js","/mobile/assets/vendor-MQ0Cojjw.js"]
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
