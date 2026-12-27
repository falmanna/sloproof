<template>
  <!-- ruleid: ignore-comment -->
  <!-- eslint-disable-next-line vue/no-v-html -->
  <!-- ruleid: unsafe-html-vue -->
  <div v-html="body" />
  <!-- ruleid: unsafe-html-vue -->
  <div :innerHTML="body" />
  <!-- ok: unsafe-html-vue -->
  <div>{{ body }}</div>
  <!-- ruleid: explicit-any -->
  <Row :item="row as any" />
  <!-- ok: explicit-any -->
  <p title="Accepts: any file">Choose any file</p>
</template>
<script setup lang="ts">
// ruleid: explicit-any
const props = defineProps<{ body: any }>();

function show(el: HTMLElement) {
  // ruleid: unsafe-html-vue
  el.innerHTML = props.body;
  // ok: unsafe-html-vue
  el.innerHTML = "";
  // ok: unsafe-html-vue
  return el.innerHTML === props.body;
}

async function load(url: string, init: RequestInit) {
  // ruleid: call-without-timeout-vue
  await fetch(path(url));
  // ruleid: call-without-timeout-vue
  await fetch(url, { method: "POST" });
  // ok: call-without-timeout-vue
  await fetch(path(url), { signal: AbortSignal.timeout(5000) });
  // ok: call-without-timeout-vue
  await fetch(url, init);
  // ok: call-without-timeout-vue
  await fetch(url, { ...init, method: "POST" });
  // ok: call-without-timeout-vue
  // once fetch(url) resolves, the page shows it
  // ruleid: call-without-timeout-vue
  await window.fetch(
    "https://api.example.com/orders", // every order
    { method: "POST" },
  );
  // ok: call-without-timeout-vue
  await fetch("https://api.example.com/orders", {
    signal: AbortSignal.timeout(5000), // five seconds
  });
  // ruleid: call-without-timeout-vue
  const slow = axios.create({ baseURL: path(url) });
  // ok: call-without-timeout-vue
  return [slow, axios.create({ baseURL: path(url), timeout: 5000 }), axios.create(config)];
}
</script>
