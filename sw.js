'use strict';

var CACHE_PREFIX = 'kanacho-static-';
var CACHE_VERSION = 'v1.6.0';
var CACHE_NAME = CACHE_PREFIX + CACHE_VERSION;
var CORE_ASSETS = [
  './',
  './index.html',
  './css/style.css',
  './js/data.js',
  './js/content.js',
  './js/score.js',
  './js/live.js',
  './js/tutor.js',
  './js/app.js',
  './favicon.svg',
  './manifest.webmanifest',
  './icons/icon-192.png',
  './icons/icon-512.png',
  './icons/icon-maskable-512.png',
  './icons/apple-touch-icon.png'
];

function isStaticPath(pathname) {
  if (pathname === '/' || pathname === '/index.html') return true;
  if (pathname.indexOf('/css/') === 0 || pathname.indexOf('/js/') === 0) return true;
  if (pathname.indexOf('/icons/') === 0) return true;
  return (
    pathname === '/favicon.svg' ||
    pathname === '/manifest.webmanifest' ||
    pathname === '/sw.js'
  );
}

function isCacheableRequest(url, request) {
  if (request.method !== 'GET') return false;
  if (url.origin !== self.location.origin) return false;
  if (url.pathname.indexOf('/api/') === 0 || url.pathname === '/api') return false;
  if (request.headers.get('authorization') || request.headers.get('x-kanacho-token')) return false;
  if (request.mode === 'navigate') return true;
  if (url.pathname === '/' || url.pathname === '/index.html') return true;
  return isStaticPath(url.pathname);
}

self.addEventListener('install', function (event) {
  event.waitUntil(
    caches.open(CACHE_NAME).then(function (cache) {
      return Promise.all(
        CORE_ASSETS.map(function (asset) {
          return fetch(new Request(asset, { cache: 'reload' }))
            .then(function (response) {
              if (response && response.ok) return cache.put(asset, response);
              return null;
            })
            .catch(function () {
              return null;
            });
        })
      );
    }).then(function () {
      return self.skipWaiting();
    })
  );
});

self.addEventListener('activate', function (event) {
  event.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(
        keys.map(function (key) {
          if (key.indexOf(CACHE_PREFIX) === 0 && key !== CACHE_NAME) {
            return caches.delete(key);
          }
          return null;
        })
      );
    }).then(function () {
      return self.clients.claim();
    })
  );
});

self.addEventListener('fetch', function (event) {
  var request = event.request;
  var url;
  try {
    url = new URL(request.url);
  } catch (err) {
    return;
  }
  if (!isCacheableRequest(url, request)) return;

  if (request.mode === 'navigate') {
    event.respondWith(
      fetch(request)
        .then(function (response) {
          if (response && response.ok) {
            var copy = response.clone();
            caches.open(CACHE_NAME).then(function (cache) {
              cache.put('./index.html', copy);
            }).catch(function () {});
          }
          return response;
        })
        .catch(function () {
          return caches.match('./index.html').then(function (cached) {
            return cached || caches.match('./') || Response.error();
          });
        })
    );
    return;
  }

  event.respondWith(
    caches.match(request, { ignoreSearch: true }).then(function (cached) {
      if (cached) return cached;
      return fetch(request).then(function (response) {
        if (response && response.ok && response.type === 'basic') {
          var copy = response.clone();
          caches.open(CACHE_NAME).then(function (cache) {
            cache.put(request, copy);
          }).catch(function () {});
        }
        return response;
      });
    })
  );
});
