// /app/static/sw.js
const CACHE_NAME = 'securcam-cache-v1';
const urlsToCache = [
  '/',
  '/view',
  '/static/css/styles.css',
  '/static/manifest.json',
  // Añade aquí todas las rutas y archivos estáticos que quieras precachear
  '/static/icons/icon-192x192.png' 
];

// Evento de Instalación: Pre-cachea los recursos esenciales
self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then(cache => {
        console.log('Cache Abierto');
        return cache.addAll(urlsToCache);
      })
  );
});

// Evento de Fetch: Intercepta peticiones para servir desde la caché
self.addEventListener('fetch', event => {
  // Solo interceptamos peticiones GET (para archivos estáticos y páginas)
  if (event.request.method === 'GET') {
    event.respondWith(
      caches.match(event.request)
        .then(response => {
          // Si encontramos algo en la caché, lo devolvemos
          if (response) {
            return response;
          }
          
          // Si no está en caché, hacemos la petición a la red
          return fetch(event.request).then(
            response => {
              // Si la petición no es válida, la ignoramos
              if(!response || response.status !== 200 || response.type !== 'basic') {
                return response;
              }

              // Clonamos la respuesta porque el stream solo se puede consumir una vez
              const responseToCache = response.clone();

              // Intentamos cachear el recurso para el futuro (estrategia Cache-aside)
              caches.open(CACHE_NAME)
                .then(cache => {
                  cache.put(event.request, responseToCache);
                });

              return response;
            }
          );
        })
    );
  }
});

// Evento de Activación: Limpia cachés antiguos
self.addEventListener('activate', event => {
  const cacheWhitelist = [CACHE_NAME];
  event.waitUntil(
    caches.keys().then(cacheNames => {
      return Promise.all(
        cacheNames.map(cacheName => {
          if (cacheWhitelist.indexOf(cacheName) === -1) {
            return caches.delete(cacheName);
          }
        })
      );
    })
  );
});