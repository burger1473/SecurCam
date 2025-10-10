importScripts('https://www.gstatic.com/firebasejs/12.4.0/firebase-app-compat.js');
importScripts('https://www.gstatic.com/firebasejs/12.4.0/firebase-messaging-compat.js');

const firebaseConfig = {
  apiKey: "AIzaSyAkUUuSyYHR9ScHlCrSEt9rlc8tK60xCPA",
  authDomain: "securcam-3e04a.firebaseapp.com",
  projectId: "securcam-3e04a",
  storageBucket: "securcam-3e04a.appspot.com",
  messagingSenderId: "359233455335",
  appId: "1:359233455335:web:93d1e745c72b84e9610e42",
  measurementId: "G-8669F4M7VJ"
};

firebase.initializeApp(firebaseConfig);

const messaging = firebase.messaging();

messaging.onBackgroundMessage(function(payload) {
  self.registration.showNotification(payload.notification.title, {
    body: payload.notification.body,
    icon: '/static/icon.png'
  });
});