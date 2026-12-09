-- ─────────────────────────────────────────────────────────────
--  킹의 추천 폰 알림 (웹 푸시)
--  Supabase → SQL Editor 에 이 파일 전체를 붙여넣고 Run 하세요.
--  여러 번 실행해도 안전합니다. (_setup.sql · _devices.sql 다음에 쓰는 파일)
--  먼저 Edge Functions 에 push-tick 함수를 만들어 둔 뒤 실행하세요 (안내문 참고).
-- ─────────────────────────────────────────────────────────────

-- 1) 알림 받는 폰 목록 (회원·관리자 누구도 직접 못 읽음. 알림 서버만 읽음)
create table if not exists public.kb_push_subs (
  endpoint   text primary key,
  p256dh     text not null,
  auth       text not null,
  code       text not null,
  device     text not null,
  prefs      jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);
alter table public.kb_push_subs enable row level security;

-- 2) 알림 서버 상태 (서명 키, 최근 보낸 자리, 중복 실행 막기)
create table if not exists public.kb_push_state (
  k  text primary key,
  v  jsonb,
  at timestamptz not null default now()
);
alter table public.kb_push_state enable row level security;

-- 3) 앱이 쓰는 공개 서명 키 (공개용 값만 돌려줌)
create or replace function public.kb_push_pubkey()
returns text language sql security definer set search_path = public as $$
  select v->>'pub' from public.kb_push_state where k = 'vapid';
$$;

-- 4) 알림 켜기: 코드·기기가 지금 유효할 때만 등록 (코드 하나에 폰 5대까지, 넘치면 오래된 것부터 지움)
create or replace function public.kb_push_subscribe(p_code text, p_device text, p_sub jsonb, p_prefs jsonb)
returns jsonb language plpgsql security definer set search_path = public as $$
declare v_code text; v_ok jsonb; v_ep text;
begin
  v_ok := public.check_device(p_code, p_device);
  if not coalesce((v_ok->>'ok')::boolean, false) then return v_ok; end if;
  v_code := upper(regexp_replace(coalesce(p_code,''), '[^A-Za-z0-9]', '', 'g'));
  v_ep := p_sub->>'endpoint';
  if v_ep is null or v_ep !~ '^https://' or length(v_ep) > 1000
     or coalesce(p_sub#>>'{keys,p256dh}','') = '' or coalesce(p_sub#>>'{keys,auth}','') = '' then
    return jsonb_build_object('ok', false, 'reason', 'bad_input');
  end if;
  insert into public.kb_push_subs(endpoint, p256dh, auth, code, device, prefs)
  values (v_ep, p_sub#>>'{keys,p256dh}', p_sub#>>'{keys,auth}', v_code, p_device, coalesce(p_prefs,'{}'::jsonb))
  on conflict (endpoint) do update
    set p256dh = excluded.p256dh, auth = excluded.auth, code = excluded.code,
        device = excluded.device, prefs = excluded.prefs;
  delete from public.kb_push_subs where endpoint in (
    select endpoint from public.kb_push_subs where code = v_code
     order by created_at desc offset 5);
  return jsonb_build_object('ok', true);
end;
$$;

-- 5) 알림 끄기 (주소를 아는 그 폰만 끌 수 있음)
create or replace function public.kb_push_unsubscribe(p_endpoint text)
returns jsonb language sql security definer set search_path = public as $$
  delete from public.kb_push_subs where endpoint = p_endpoint;
  select jsonb_build_object('ok', true);
$$;

-- 6) 보낼 대상: 코드가 살아 있고 그 기기가 아직 등록돼 있는 폰만 (알림 서버 전용)
create or replace function public.kb_push_targets()
returns table(endpoint text, p256dh text, auth text, prefs jsonb)
language sql security definer set search_path = public as $$
  select s.endpoint, s.p256dh, s.auth, s.prefs
    from public.kb_push_subs s join public.members m on m.code = s.code
   where m.active
     and s.device = any((coalesce(m.devices,'{}'))[1:greatest(1, least(coalesce(m.max_devices,2),20))]);
$$;

revoke all on function public.kb_push_pubkey() from public;
revoke all on function public.kb_push_subscribe(text,text,jsonb,jsonb) from public;
revoke all on function public.kb_push_unsubscribe(text) from public;
revoke all on function public.kb_push_targets() from public, anon, authenticated;
grant execute on function public.kb_push_pubkey() to anon, authenticated;
grant execute on function public.kb_push_subscribe(text,text,jsonb,jsonb) to anon, authenticated;
grant execute on function public.kb_push_unsubscribe(text) to anon, authenticated;
grant execute on function public.kb_push_targets() to service_role;

-- 알림 서버(service_role)가 두 표를 읽고 쓸 수 있게 (회원용 anon 에는 주지 않음)
grant select, insert, update, delete on public.kb_push_subs, public.kb_push_state to service_role;
revoke all on public.kb_push_subs, public.kb_push_state from anon, authenticated;

-- 7) 1분마다 알림 서버 부르기 (서울 지역에서 실행 → 바이낸스 시세가 앱과 같음)
create extension if not exists pg_cron;
create extension if not exists pg_net;
select cron.unschedule(jobid) from cron.job where jobname = 'kb-push-tick';
select cron.schedule('kb-push-tick', '* * * * *', $job$
  select net.http_post(
    url     := 'https://xturinwrucsexxnbkmfl.supabase.co/functions/v1/push-tick',
    headers := '{"Content-Type":"application/json","x-region":"ap-northeast-2"}'::jsonb,
    body    := '{}'::jsonb,
    timeout_milliseconds := 50000);
$job$);

-- 8) 확인용: 1~2분 뒤 아래가 'vapid' 한 줄을 보여주면 알림 서버가 돌고 있는 것입니다
select k, at from public.kb_push_state order by k;
