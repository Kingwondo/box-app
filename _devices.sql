-- ─────────────────────────────────────────────────────────────
--  기기 한도(코드마다 다르게) + 상단 고정
--  Supabase → SQL Editor 에 이 파일 전체를 붙여넣고 Run 하세요.
--  한 번만 실행하면 됩니다. 여러 번 실행해도 안전합니다.
--  (_setup.sql 을 이미 실행한 뒤에 쓰는 파일입니다)
-- ─────────────────────────────────────────────────────────────

-- 1) 칸 추가: 기기 목록, 기기 한도(기본 2), 상단 고정
alter table public.members add column if not exists devices     text[]  not null default '{}';
alter table public.members add column if not exists max_devices integer not null default 2;
alter table public.members add column if not exists pinned      boolean not null default false;

-- 2) 지금 등록된 기기 2대를 새 목록으로 옮깁니다 (최근 것이 앞)
update public.members
   set devices = array_remove(array[device_a, device_b], null)
 where cardinality(devices) = 0
   and (device_a is not null or device_b is not null);

-- 3) 코드 입력 → 기기 등록 (코드마다 max_devices 대까지, 넘치면 가장 오래된 기기 잠김)
create or replace function public.redeem_code(p_code text, p_device text)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  m        public.members%rowtype;
  v_code   text;
  v_max    integer;
  v_list   text[];
  pushed   boolean := false;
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

  v_max  := greatest(1, least(coalesce(m.max_devices, 2), 20));
  v_list := coalesce(m.devices, '{}');

  if p_device = any(v_list[1:v_max]) then
    v_list := v_list[1:v_max];
  else
    v_list := array_prepend(p_device, array_remove(v_list, p_device));
    if cardinality(v_list) > v_max then
      pushed := true;
      v_list := v_list[1:v_max];
    end if;
  end if;

  -- 기기 전환 횟수는 "이미 등록된 기기를 밀어낸 경우"에만 셉니다.
  if pushed then
    bumped := case when m.switch_day = current_date then m.switch_count + 1 else 1 end;
  else
    bumped := m.switch_count;
  end if;

  update public.members
     set devices      = v_list,
         device_a     = v_list[1],
         device_b     = v_list[2],
         switch_count = bumped,
         switch_day   = case when pushed then current_date else m.switch_day end,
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
  v_max  integer;
begin
  v_code := upper(regexp_replace(coalesce(p_code,''), '[^A-Za-z0-9]', '', 'g'));

  select * into m from public.members where code = v_code;
  if not found then
    return jsonb_build_object('ok', false, 'reason', 'not_found');
  end if;
  if not m.active then
    return jsonb_build_object('ok', false, 'reason', 'blocked');
  end if;

  v_max := greatest(1, least(coalesce(m.max_devices, 2), 20));
  if p_device is null or not (p_device = any((coalesce(m.devices, '{}'))[1:v_max])) then
    return jsonb_build_object('ok', false, 'reason', 'other_device');
  end if;

  update public.members set last_seen = now() where id = m.id;
  return jsonb_build_object('ok', true, 'name', m.name);
end;
$$;

revoke all on function public.redeem_code(text, text)  from public;
revoke all on function public.check_device(text, text) from public;
grant execute on function public.redeem_code(text, text)  to anon, authenticated;
grant execute on function public.check_device(text, text) to anon, authenticated;

-- 5) 맛보기용 테스트 코드: 기기 5대 + 상단 고정
update public.members set max_devices = 5, pinned = true where code = 'ZAN9TFHMQ2';

-- 6) 확인용
select code, name, max_devices, pinned, cardinality(devices) as 등록기기
  from public.members where code = 'ZAN9TFHMQ2';
