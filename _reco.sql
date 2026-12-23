-- ─────────────────────────────────────────────────────────────
--  킹의 추천 고정 상태를 앱이 읽는 창구 (소유자 12/23)
--  Supabase → SQL Editor 에 이 파일 전체를 붙여넣고 Run 하세요. 여러 번 실행해도 안전합니다.
--  _push.sql 과 push-tick 함수가 이미 있어야 합니다.
--  지금 추천 하나와 직전 결과만 돌려줍니다 (회원 정보·서명 키는 나가지 않음).
-- ─────────────────────────────────────────────────────────────
create or replace function public.kb_reco()
returns jsonb language sql stable security definer set search_path = public as $$
  select jsonb_build_object('v', v, 'age', extract(epoch from now() - at), 'now', floor(extract(epoch from now()) * 1000))
    from public.kb_push_state where k = 'reco';
$$;
revoke all on function public.kb_reco() from public;
grant execute on function public.kb_reco() to anon, authenticated;

-- 확인용: 함수를 새로 붙여 넣고 1~2분 뒤 실행하면 지금 추천이 보입니다
select public.kb_reco();
