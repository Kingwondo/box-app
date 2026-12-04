-- ─────────────────────────────────────────────────────────────
--  박스 계산기 회원 코드 체계
--  Supabase → SQL Editor 에 이 파일 전체를 붙여넣고 Run 하세요.
--  한 번만 실행하면 됩니다.
-- ─────────────────────────────────────────────────────────────

-- 1) 회원 테이블
create table if not exists public.members (
  id           uuid primary key default gen_random_uuid(),
  code         text not null unique,
  name         text not null default '',
  memo         text not null default '',
  active       boolean not null default true,
  device_a     text,
  device_b     text,
  last_seen    timestamptz,
  switch_count integer not null default 0,
  switch_day   date,
  created_at   timestamptz not null default now()
);

alter table public.members enable row level security;

-- 2) 관리자(소유자)만 테이블에 직접 접근. 그 외에는 아무도 못 읽고 못 씁니다.
drop policy if exists members_admin_all on public.members;
create policy members_admin_all on public.members
  for all
  to authenticated
  using      ( (auth.jwt() ->> 'email') = 'woi834@gmail.com' )
  with check ( (auth.jwt() ->> 'email') = 'woi834@gmail.com' );

-- 3) 코드 입력 → 기기 등록 (기기 2대까지)
create or replace function public.redeem_code(p_code text, p_device text)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  m        public.members%rowtype;
  v_code   text;
  switched boolean := false;
  bumped   integer;
begin
  v_code := upper(regexp_replace(coalesce(p_code,''), '[^A-Za-z0-9]', '', 'g'));

  if length(v_code) < 6 or p_device is null or length(p_device) < 12 then
    return jsonb_build_object('ok', false, 'reason', 'bad_input');
  end if;

  select * into m from public.members where code = v_code;
  if not found then
    return jsonb_build_object('ok', false, 'reason', 'not_found');
  end if;
  if not m.active then
    return jsonb_build_object('ok', false, 'reason', 'blocked');
  end if;

  switched := (m.device_a is distinct from p_device)
          and (m.device_b is distinct from p_device);

  -- 기기 전환 횟수는 "이미 등록된 기기를 밀어낸 경우"에만 셉니다.
  if switched and m.device_a is not null then
    if m.switch_day = current_date then
      bumped := m.switch_count + 1;
    else
      bumped := 1;
    end if;
  else
    bumped := m.switch_count;
  end if;

  update public.members
     set device_b     = case when switched then m.device_a else m.device_b end,
         device_a     = case when switched then p_device  else m.device_a end,
         switch_count = bumped,
         switch_day   = case when switched and m.device_a is not null
                             then current_date else m.switch_day end,
         last_seen    = now()
   where id = m.id;

  return jsonb_build_object('ok', true, 'name', m.name);
end;
$$;

-- 4) 1분마다 "아직 이 기기 맞나" 확인
create or replace function public.check_device(p_code text, p_device text)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  m      public.members%rowtype;
  v_code text;
begin
  v_code := upper(regexp_replace(coalesce(p_code,''), '[^A-Za-z0-9]', '', 'g'));

  select * into m from public.members where code = v_code;
  if not found then
    return jsonb_build_object('ok', false, 'reason', 'not_found');
  end if;
  if not m.active then
    return jsonb_build_object('ok', false, 'reason', 'blocked');
  end if;
  if (m.device_a is distinct from p_device) and (m.device_b is distinct from p_device) then
    return jsonb_build_object('ok', false, 'reason', 'other_device');
  end if;

  update public.members set last_seen = now() where id = m.id;
  return jsonb_build_object('ok', true, 'name', m.name);
end;
$$;

-- 5) 함수 호출 권한: 앱(anon)이 이 두 함수만 부를 수 있게.
--    테이블 자체는 여전히 못 건드립니다.
revoke all on function public.redeem_code(text, text)  from public;
revoke all on function public.check_device(text, text) from public;
grant execute on function public.redeem_code(text, text)  to anon, authenticated;
grant execute on function public.check_device(text, text) to anon, authenticated;

-- 6) 확인용
select 'setup done' as status;
