require('Base/LevelDesignNormal')

local directory = '/data/data/com.miHoYo.bh3oversea/files/gm-mailbox/'
local models = {'UlyssesFast', 'DeadWalker', 'RobotAssistant'}
local allowed = {}
for _, model in ipairs(models) do
    allowed[model] = true
end
local allowed_hp = {
    [100] = true, [200] = true, [500] = true, [1000] = true,
    [2000] = true, [5000] = true, [10000] = true, [20000] = true,
    [50000] = true, [100000] = true,
}
local full_sp = 'Level_Avatar_FullSP'

local function read_line(name)
    local file = io.open(directory .. name, 'r')
    if not file then return end
    local line = file:read('*l') or ''
    file:close()
    return line
end

local function read_settings()
    local line = read_line('battle-lab') or ''
    local token, revision, model, ai, hp, life, shield =
        line:match('^(%x+) (%d+) (%w+) ([01]) (%d+) (%a+) (%a+)$')
    if not token or #token ~= 32 or not allowed[model] then return end
    revision, hp = tonumber(revision), tonumber(hp)
    if revision < 1 or revision > 2147483647 then return end
    if not allowed_hp[hp] then return end
    if life ~= 'normal' and life ~= 'true' then return end
    if shield ~= 'none' and shield ~= 'normal' then return end
    return token, revision, model, ai == '1', hp / 100, life == 'true', shield == 'normal'
end

local function acknowledge(name, token, revision)
    local path = directory .. name
    local temporary = path .. '.tmp'
    local file, open_error = io.open(temporary, 'w')
    if not file then error(open_error) end
    local written, write_error = file:write(token, ' ', tostring(revision), '\n')
    local closed, close_error = file:close()
    if not written or not closed then error(write_error or close_error) end
    local renamed, rename_error = os.rename(temporary, path)
    if not renamed then error(rename_error) end
end

local function spawn_target(model, attacks, hp, invincible, shield)
    local attributes = {}
    if hp ~= 1 then
        attributes.MP_Monster_HPRatio = {HPRatio = hp - 1}
    end
    if invincible then
        attributes.Monster_Invincible_WithoutEffect = {InvincibleDuration = 99999}
    end
    local wave = {
        model, 1, 'Spawn104',
        name = 'BattleLabTarget',
        disableBehaviorWhenInit = not attacks,
        skipBorn = true,
        attr = attributes,
    }
    if shield then table.insert(wave, 1, 'Elite') end
    local targets = create_monster(wave, LevelDesign:GetNPCHardLevel())
    local target = targets[1]
    if not target then error('Practice target was not created') end
    return target
end

level = {}

local function is_target_dead(target)
    local ok, alive = pcall(function() return LevelDesign:IsMonsterAlive(target) end)
    return ok and not alive
end

function level.practice()
    local session, applied, applied_sp
    local current_target, cur_model, cur_attacks, cur_hp, cur_invincible, cur_shield
    while true do
        local token, revision, model, attacks, hp, invincible, shield = read_settings()
        if token and (not session or token == session and revision > applied) then
            if applied then
                LevelDesign:ClearAllMonsters(false)
                reset_monster_name_table()
                coroutine.yield {'LDEvtWaitForSeconds', 0.1}
            end
            current_target = spawn_target(model, attacks, hp, invincible, shield)
            coroutine.yield {'LDEvtWaitForSeconds', 0.1}
            if not attacks then
                LevelDesign:DisableMonsterRootMotionAndAI(current_target)
            end
            acknowledge('battle-ack', token, revision)
            session, applied = token, revision
            cur_model, cur_attacks, cur_hp, cur_invincible, cur_shield = model, attacks, hp, invincible, shield
        elseif session and current_target and is_target_dead(current_target) then
            coroutine.yield {'LDEvtWaitForSeconds', 0.8}
            reset_monster_name_table()
            current_target = spawn_target(cur_model, cur_attacks, cur_hp, cur_invincible, cur_shield)
            coroutine.yield {'LDEvtWaitForSeconds', 0.1}
            if not cur_attacks then
                LevelDesign:DisableMonsterRootMotionAndAI(current_target)
            end
        end
        if session and token == session then
            local sp_token, sp_revision = (read_line('battle-sp') or ''):match('^(%x+) (%d+)$')
            sp_revision = tonumber(sp_revision) or 0
            if sp_token == session and sp_revision > (applied_sp or 0) and sp_revision <= 2147483647 then
                LevelDesign:AddNewAbilityToAvatar(true, full_sp, 'Default')
                coroutine.yield {'LDEvtWaitForSeconds', 0.1}
                LevelDesign:RemoveLevelActorAbility(full_sp)
                acknowledge('battle-sp-ack', session, sp_revision)
                applied_sp = sp_revision
            end
        end
        coroutine.yield {'LDEvtWaitForSeconds', 0.3}
    end
end

function level.main()
    preset(level)
    main()
end

level.preloads = {monsters = {}}
for _, model in ipairs(models) do
    table.insert(level.preloads.monsters, {model, 'Default'})
end
level.leveldata = {
    begin_section = 'practice',
    bgm = 'SFC_01',
    ai_attack_max_num = 1,
    practice = {
        stage = 'St_Freyja_12',
        born = 'Spawn103',
        waves = {
            {'count_begin'},
            {'Func', 'practice'},
        },
    },
}

return level
