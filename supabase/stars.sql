-- 직접 고른 종목(☆) 기록. Supabase > SQL Editor 에 통째로 붙여 넣고 Run. 여러 번 돌려도 안전.
-- 종목·날짜·그날 종가만 둔다 (산 가격·금액·계좌는 넣지 않음). 로그인한 본인 줄만 보이고 고칠 수 있다.
create table if not exists public.stars (
  user_id uuid not null default auth.uid() references auth.users (id) on delete cascade,
  code    text not null check (code ~ '^[0-9A-Z]{6}$'),
  added   date not null,                    -- 담은 날 (스캔 날짜)
  name    text not null check (length(name) <= 60),
  px      numeric not null check (px > 0),  -- 담은 날 종가
  st      text not null default '',         -- 담은 날 스캔 등급
  rm      date,                             -- 뺀 날. added 와 같으면 잘못 누른 것
  t       bigint not null default 0,        -- 마지막으로 바꾼 때 (밀리초). 기기끼리 맞출 때 늦은 쪽이 이김
  primary key (user_id, code, added)
);
alter table public.stars enable row level security;
revoke all on public.stars from anon;
grant select, insert, update on public.stars to authenticated;
drop policy if exists "본인 것만 보기" on public.stars;
drop policy if exists "본인 것만 넣기" on public.stars;
drop policy if exists "본인 것만 고치기" on public.stars;
create policy "본인 것만 보기" on public.stars for select to authenticated using ((select auth.uid()) = user_id);
create policy "본인 것만 넣기" on public.stars for insert to authenticated with check ((select auth.uid()) = user_id);
create policy "본인 것만 고치기" on public.stars for update to authenticated using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id);
