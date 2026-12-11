//! Deterministic integration tests for the tank simulation.
//!
//! Each test builds an `Engine` with a fixed seed and a scratch score file,
//! then drives it with scripted `InputState` values.

use std::path::PathBuf;

use rust_tanks::game::engine::{
    parse_high_score, save_high_score, wave_composition, Engine, TOTAL_STAGES,
};
use rust_tanks::game::entities::{
    speeds, Bullet, BulletOwner, Enemy, EnemyKind, PowerUp, PowerUpKind,
};
use rust_tanks::game::map::{stage_map, GameMap, Tile, MAP_H, MAP_W};
use rust_tanks::game::types::{Dir, GameState, InputState, Pos};

fn temp_score_path(name: &str) -> PathBuf {
    std::env::temp_dir().join(format!(
        "rust_tanks_test_{name}_{}.json",
        std::process::id()
    ))
}

fn playing(stage: u32, seed: u64, name: &str) -> Engine {
    let mut engine = Engine::new(seed, stage, temp_score_path(name));
    engine.start_game(stage);
    engine
}

fn tick(engine: &mut Engine, input: InputState) {
    engine.tick(33, &input);
}

fn tick_n(engine: &mut Engine, n: u64) {
    for _ in 0..n {
        tick(engine, InputState::default());
    }
}

fn input_dir(dir: Dir) -> InputState {
    InputState {
        dir: Some(dir),
        ..InputState::default()
    }
}

fn player_pos(engine: &Engine) -> Pos {
    engine
        .player
        .as_ref()
        .map(|p| p.pos)
        .unwrap_or(Pos::new(999, 999))
}

// 1. Map parsing and validation -------------------------------------------

#[test]
fn all_stages_parse_with_valid_structure() {
    for stage in 1..=TOTAL_STAGES {
        let src = stage_map(stage).expect("stage map exists");
        let map = GameMap::from_ascii(src).unwrap_or_else(|e| panic!("stage {stage}: {e}"));
        assert_eq!(map.w, MAP_W);
        assert_eq!(map.h, MAP_H);
        assert!(!map.player_spawns.is_empty());
        // Three distinct enemy spawn points in the top rows.
        let spawns = map.enemy_spawns;
        assert_ne!(spawns[0], spawns[1]);
        assert_ne!(spawns[1], spawns[2]);
        assert_ne!(spawns[0], spawns[2]);
        for s in spawns {
            assert!(s.y <= 1);
        }
        // Base near the bottom center.
        assert!(map.base_pos.y >= MAP_H - 2);
        assert!(map.base_pos.x >= 11 && map.base_pos.x <= 14);
    }
}

#[test]
fn minimal_fallback_map_is_valid() {
    let map = GameMap::minimal();
    assert_eq!(map.tile(map.base_pos), Tile::Base);
    assert!(!map.player_spawns.is_empty());
    // Fallback never panics and always has three spawns.
    assert_eq!(map.enemy_spawns.len(), 3);
}

// 2. Collisions: terrain blocks tanks, water passes bullets, ice slides ----

#[test]
fn water_blocks_tanks_but_bullets_fly_over() {
    let mut engine = playing(2, 11, "water");
    // Stage 2 has a water band at rows 12-13, columns 0..9.
    let start = Pos::new(5, 11);
    assert_eq!(engine.map.tile_at(Pos::new(5, 12)), Some(Tile::Water));
    engine.player.as_mut().unwrap().pos = start;
    engine.player.as_mut().unwrap().dir = Dir::Down;

    // Tanks cannot enter the water.
    for _ in 0..30 {
        tick(&mut engine, input_dir(Dir::Down));
    }
    assert_eq!(player_pos(&engine), start);

    // A bullet flies over the same water tiles.
    engine.bullets.push(Bullet::new(
        BulletOwner::Player,
        start,
        Dir::Down,
        speeds::BULLET_SPEED,
        false,
    ));
    let mut saw_first = false;
    let mut saw_second = false;
    for _ in 0..40 {
        tick(&mut engine, InputState::default());
        if let Some(b) = engine.bullets.first() {
            let t = b.tile();
            if t.x == 5 && t.y == 12 {
                saw_first = true;
            }
            if t.x == 5 && t.y == 13 {
                saw_second = true;
            }
        }
    }
    assert!(saw_first && saw_second, "bullet must cross water tiles");
}

#[test]
fn walls_block_tanks() {
    let mut engine = playing(1, 12, "walls");
    // Stage 1: brick at (6,6), empty at (6,5).
    assert_eq!(engine.map.tile(Pos::new(6, 6)), Tile::Brick(2));
    engine.player.as_mut().unwrap().pos = Pos::new(6, 5);
    engine.player.as_mut().unwrap().dir = Dir::Down;
    for _ in 0..60 {
        tick(&mut engine, input_dir(Dir::Down));
    }
    assert_eq!(player_pos(&engine), Pos::new(6, 5));
}

#[test]
fn ice_gives_sliding_inertia() {
    // With ice: stage 2 has ice at (12,9).
    let mut engine = playing(2, 13, "ice");
    engine.player.as_mut().unwrap().pos = Pos::new(12, 8);
    engine.player.as_mut().unwrap().dir = Dir::Down;
    // Move onto the ice tile.
    for _ in 0..20 {
        tick(&mut engine, input_dir(Dir::Down));
        if player_pos(&engine).y >= 9 {
            break;
        }
    }
    assert_eq!(player_pos(&engine).y, 9);
    // Release the controls: the tank must keep sliding downstream.
    let landed = player_pos(&engine);
    tick_n(&mut engine, 40);
    assert!(
        player_pos(&engine).y > landed.y,
        "tank should slide off the ice, got {:?}",
        player_pos(&engine)
    );

    // Control case: same situation without ice, the tank stops.
    let mut engine = playing(2, 13, "ice_control");
    engine.player.as_mut().unwrap().pos = Pos::new(5, 8);
    engine.player.as_mut().unwrap().dir = Dir::Down;
    for _ in 0..20 {
        tick(&mut engine, input_dir(Dir::Down));
        if player_pos(&engine).y >= 9 {
            break;
        }
    }
    assert_eq!(player_pos(&engine).y, 9);
    let stopped = player_pos(&engine);
    tick_n(&mut engine, 40);
    assert_eq!(player_pos(&engine), stopped, "no ice, no slide");
}

// 3. Brick destruction; steel only pierces at gun level 3 ------------------

#[test]
fn brick_takes_two_hits_shows_crack() {
    let mut engine = playing(1, 14, "brick");
    engine.player.as_mut().unwrap().pos = Pos::new(6, 5);
    engine.player.as_mut().unwrap().dir = Dir::Down;
    let brick = Pos::new(6, 6);

    tick(
        &mut engine,
        InputState {
            fire: true,
            ..InputState::default()
        },
    );
    tick_n(&mut engine, 10);
    assert_eq!(
        engine.map.tile(brick),
        Tile::Brick(1),
        "first hit cracks the brick"
    );

    tick(
        &mut engine,
        InputState {
            fire: true,
            ..InputState::default()
        },
    );
    tick_n(&mut engine, 10);
    assert_eq!(engine.map.tile(brick), Tile::Empty, "second hit removes it");
}

#[test]
fn steel_only_pierces_at_gun_level_3() {
    let mut engine = playing(1, 15, "steel");
    engine.player.as_mut().unwrap().pos = Pos::new(12, 5);
    engine.player.as_mut().unwrap().dir = Dir::Down;
    let steel = Pos::new(12, 6);
    assert_eq!(engine.map.tile(steel), Tile::Steel);

    // Gun levels 0..2 cannot pierce steel.
    for level in 0..3 {
        engine.player.as_mut().unwrap().gun_level = level;
        tick(
            &mut engine,
            InputState {
                fire: true,
                ..InputState::default()
            },
        );
        tick_n(&mut engine, 10);
        assert_eq!(
            engine.map.tile(steel),
            Tile::Steel,
            "gun level {level} must not pierce steel"
        );
    }
    // Level 3 pierces.
    engine.player.as_mut().unwrap().gun_level = 3;
    tick(
        &mut engine,
        InputState {
            fire: true,
            ..InputState::default()
        },
    );
    tick_n(&mut engine, 10);
    assert_eq!(engine.map.tile(steel), Tile::Empty);
}

// 4. Bullet interactions ---------------------------------------------------

#[test]
fn opposing_bullets_destroy_each_other() {
    let mut engine = playing(1, 16, "bullet_clash");
    engine.bullets.push(Bullet::new(
        BulletOwner::Player,
        Pos::new(5, 5),
        Dir::Right,
        speeds::BULLET_SPEED,
        false,
    ));
    engine.bullets.push(Bullet::new(
        BulletOwner::Enemy(99),
        Pos::new(10, 5),
        Dir::Left,
        speeds::BULLET_SPEED,
        false,
    ));
    for _ in 0..10 {
        tick(&mut engine, InputState::default());
        if engine.bullets.is_empty() {
            break;
        }
    }
    assert!(engine.bullets.is_empty(), "head-on bullets must annihilate");
}

#[test]
fn enemy_bullets_do_not_hit_other_enemies() {
    let mut engine = playing(1, 17, "no_friendly_fire");
    let mut enemy = Enemy::new(1, EnemyKind::Basic, Pos::new(10, 5), false);
    enemy.spawn_grace = 1000; // hold still for the test
    engine.enemies.push(enemy);
    engine.bullets.push(Bullet::new(
        BulletOwner::Enemy(1),
        Pos::new(5, 5),
        Dir::Right,
        speeds::BULLET_SPEED,
        false,
    ));
    tick_n(&mut engine, 30);
    assert_eq!(
        engine.enemies.len(),
        1,
        "enemy tank survived its own bullet"
    );
    assert_eq!(engine.enemies[0].hp, 1);
    assert!(engine.bullets.is_empty(), "bullet left the map");
}

// 5. Armored tanks ---------------------------------------------------------

#[test]
fn armored_tank_dies_on_fourth_hit() {
    let mut engine = playing(1, 18, "armored");
    let mut enemy = Enemy::new(1, EnemyKind::Armored, Pos::new(20, 13), false);
    enemy.spawn_grace = 1000;
    engine.enemies.push(enemy);

    let shoot = |engine: &mut Engine| {
        engine.bullets.push(Bullet::new(
            BulletOwner::Player,
            Pos::new(20, 11),
            Dir::Down,
            speeds::BULLET_SPEED,
            false,
        ));
        tick_n(engine, 6);
    };

    shoot(&mut engine);
    assert_eq!(engine.enemies.len(), 1);
    assert_eq!(engine.enemies[0].hp, 3);
    shoot(&mut engine);
    assert_eq!(engine.enemies[0].hp, 2);
    shoot(&mut engine);
    assert_eq!(engine.enemies[0].hp, 1);
    let score_before = engine.score;
    shoot(&mut engine);
    assert!(engine.enemies.is_empty(), "fourth hit must destroy it");
    assert_eq!(engine.score - score_before, EnemyKind::Armored.score());
}

// 6. Base destruction ends the game ----------------------------------------

#[test]
fn player_bullet_on_base_ends_game() {
    let mut engine = playing(1, 19, "base_player");
    // Clear a straight firing lane above the base.
    engine.map.set_tile(Pos::new(12, 24), Tile::Empty);
    engine.bullets.push(Bullet::new(
        BulletOwner::Player,
        Pos::new(12, 22),
        Dir::Down,
        speeds::BULLET_SPEED,
        false,
    ));
    tick_n(&mut engine, 60);
    assert!(engine.base_destroyed);
    assert_eq!(engine.state, GameState::GameOver);
}

#[test]
fn enemy_bullet_on_base_ends_game() {
    let mut engine = playing(1, 20, "base_enemy");
    engine.map.set_tile(Pos::new(12, 24), Tile::Empty);
    engine.bullets.push(Bullet::new(
        BulletOwner::Enemy(1),
        Pos::new(12, 22),
        Dir::Down,
        speeds::BULLET_SPEED,
        false,
    ));
    tick_n(&mut engine, 60);
    assert!(engine.base_destroyed);
    assert_eq!(engine.state, GameState::GameOver);
}

// 7. Power-ups ---------------------------------------------------------------

fn give_powerup(engine: &mut Engine, kind: PowerUpKind) {
    let pos = engine.player.as_ref().map(|p| p.pos).unwrap();
    engine.powerups.push(PowerUp {
        kind,
        pos,
        ttl: 100,
    });
    tick(engine, InputState::default());
}

#[test]
fn star_raises_gun_level_and_caps_at_3() {
    let mut engine = playing(1, 21, "star");
    assert_eq!(engine.player.as_ref().unwrap().gun_level, 0);
    give_powerup(&mut engine, PowerUpKind::Star);
    assert_eq!(engine.player.as_ref().unwrap().gun_level, 1);
    give_powerup(&mut engine, PowerUpKind::Star);
    give_powerup(&mut engine, PowerUpKind::Star);
    assert_eq!(engine.player.as_ref().unwrap().gun_level, 3);
    give_powerup(&mut engine, PowerUpKind::Star);
    assert_eq!(engine.player.as_ref().unwrap().gun_level, 3, "capped at 3");
}

#[test]
fn helmet_shield_blocks_enemy_bullet() {
    let mut engine = playing(1, 22, "helmet");
    engine.player.as_mut().unwrap().shield_ticks = 0;
    give_powerup(&mut engine, PowerUpKind::Helmet);
    assert!(engine.player.as_ref().unwrap().shield_ticks >= speeds::HELMET_TICKS);
    let lives = engine.lives;
    let pos = engine.player.as_ref().map(|p| p.pos).unwrap();
    // Enemy bullet right above the player, aimed down.
    engine.bullets.push(Bullet::new(
        BulletOwner::Enemy(1),
        Pos::new(pos.x, pos.y - 1),
        Dir::Down,
        speeds::BULLET_SPEED,
        false,
    ));
    tick_n(&mut engine, 10);
    assert_eq!(engine.lives, lives, "shield must block the hit");
    assert!(engine.player.is_some());
}

#[test]
fn timer_freezes_enemies() {
    let mut engine = playing(1, 23, "timer");
    engine
        .enemies
        .push(Enemy::new(1, EnemyKind::Basic, Pos::new(12, 5), false));
    tick_n(&mut engine, 2);
    let before = engine.enemies[0].pos;
    give_powerup(&mut engine, PowerUpKind::Timer);
    assert!(engine.freeze_ticks > 0);
    tick_n(&mut engine, 20);
    assert_eq!(
        engine.enemies[0].pos, before,
        "frozen enemies must not move"
    );
}

#[test]
fn shovel_steelizes_base_then_restores_brick() {
    let mut engine = playing(1, 24, "shovel");
    let wall = Pos::new(12, 24);
    assert_eq!(engine.map.tile(wall), Tile::Brick(2));
    give_powerup(&mut engine, PowerUpKind::Shovel);
    assert_eq!(engine.map.tile(wall), Tile::Steel);
    assert!(engine.shovel_timer > 0);
    tick_n(&mut engine, speeds::SHOVEL_TICKS as u64 + 5);
    assert_eq!(
        engine.map.tile(wall),
        Tile::Brick(2),
        "brick must return after the shovel timer"
    );
    // All three wall tiles restored.
    for pos in [Pos::new(11, 25), Pos::new(13, 25), wall] {
        assert!(matches!(engine.map.tile(pos), Tile::Brick(_)));
    }
}

#[test]
fn grenade_destroys_all_active_enemies() {
    let mut engine = playing(1, 25, "grenade");
    for id in 1..=3 {
        let mut e = Enemy::new(id, EnemyKind::Basic, Pos::new(2 + id as u32, 5), false);
        e.spawn_grace = 1000;
        engine.enemies.push(e);
    }
    let score_before = engine.score;
    give_powerup(&mut engine, PowerUpKind::Grenade);
    assert!(engine.enemies.is_empty());
    assert_eq!(engine.score - score_before, 3 * EnemyKind::Basic.score());
}

#[test]
fn extra_life_increases_lives() {
    let mut engine = playing(1, 26, "extralife");
    let lives = engine.lives;
    give_powerup(&mut engine, PowerUpKind::ExtraLife);
    assert_eq!(engine.lives, lives + 1);
}

#[test]
fn marked_enemy_drops_a_powerup() {
    let mut engine = playing(1, 27, "marked_drop");
    let mut e = Enemy::new(1, EnemyKind::Basic, Pos::new(20, 13), true);
    e.spawn_grace = 1000;
    engine.enemies.push(e);
    engine.bullets.push(Bullet::new(
        BulletOwner::Player,
        Pos::new(20, 11),
        Dir::Down,
        speeds::BULLET_SPEED,
        false,
    ));
    tick_n(&mut engine, 10);
    assert_eq!(engine.powerups.len(), 1, "marked tank must drop a bonus");
}

// 8. Determinism, waves, stage flow -----------------------------------------

fn state_signature(engine: &Engine) -> String {
    let mut s = format!(
        "{:?} score={} lives={} stage={} tick={}",
        engine.state, engine.score, engine.lives, engine.stage, engine.tick_count
    );
    if let Some(p) = &engine.player {
        s += &format!(
            " P({},{}) dir={:?} gun={}",
            p.pos.x, p.pos.y, p.dir, p.gun_level
        );
    }
    for e in &engine.enemies {
        s += &format!(
            " E({},{}) {:?} hp={} dir={:?}",
            e.pos.x, e.pos.y, e.kind, e.hp, e.dir
        );
    }
    for b in &engine.bullets {
        s += &format!(" B({},{} {:?})", b.qx, b.qy, b.dir);
    }
    for p in &engine.powerups {
        s += &format!(" U({},{}) {:?}", p.pos.x, p.pos.y, p.kind);
    }
    s
}

fn scripted_input(t: u64) -> InputState {
    let dir = match t / 15 % 4 {
        0 => Some(Dir::Down),
        1 => Some(Dir::Right),
        2 => Some(Dir::Up),
        _ => Some(Dir::Left),
    };
    InputState {
        dir,
        fire: t.is_multiple_of(11),
        ..InputState::default()
    }
}

#[test]
fn same_seed_produces_identical_simulation() {
    let run = || {
        let mut engine = Engine::new(777, 1, temp_score_path("determinism"));
        engine.start_game(1);
        for t in 0..600 {
            let input = scripted_input(t);
            engine.tick(33, &input);
        }
        state_signature(&engine)
    };
    let a = run();
    let b = run();
    assert_eq!(a, b, "same seed must produce the same world");
}

#[test]
fn waves_spawn_and_respect_field_limit() {
    let mut engine = playing(1, 28, "waves");
    for _ in 0..400 {
        tick(&mut engine, InputState::default());
        assert!(engine.enemies.len() <= 4, "max 4 enemies on the field");
    }
    assert!(engine.spawned_total > 0, "enemies must spawn");
    assert!(engine.remaining_enemies() > 0);
}

#[test]
fn stage_clear_advances_to_victory() {
    let mut engine = playing(1, 29, "flow");
    for stage in 1..=TOTAL_STAGES {
        assert_eq!(engine.stage, stage);
        // Wipe the wave to force the clear condition.
        engine.spawn_queue.clear();
        engine.enemies.clear();
        tick_n(&mut engine, 5);
        assert_eq!(engine.state, GameState::StageClear, "stage {stage}");
        // Let the input grace expire, then confirm.
        tick_n(&mut engine, 15);
        tick(
            &mut engine,
            InputState {
                fire: true,
                ..InputState::default()
            },
        );
    }
    assert_eq!(engine.state, GameState::Victory);
}

#[test]
fn pause_and_restart_work() {
    let mut engine = playing(1, 30, "pause_restart");
    tick_n(&mut engine, 15); // input grace
    tick(
        &mut engine,
        InputState {
            pause: true,
            ..InputState::default()
        },
    );
    assert_eq!(engine.state, GameState::Paused);
    let frozen_pos = player_pos(&engine);
    tick_n(&mut engine, 20);
    assert_eq!(player_pos(&engine), frozen_pos, "paused world is frozen");
    tick(
        &mut engine,
        InputState {
            pause: true,
            ..InputState::default()
        },
    );
    assert_eq!(engine.state, GameState::Playing);

    // Restart resets the stage.
    engine.lives = 1;
    tick_n(&mut engine, 15);
    tick(
        &mut engine,
        InputState {
            restart: true,
            ..InputState::default()
        },
    );
    assert_eq!(engine.state, GameState::Playing);
    assert_eq!(engine.lives, 3);
    assert_eq!(engine.spawn_queue.len(), wave_composition(1).len());
}

#[test]
fn player_death_costs_a_life_and_respawns() {
    let mut engine = playing(1, 31, "death");
    let lives = engine.lives;
    // Drop an enemy bullet right on the player.
    let pos = engine.player.as_ref().map(|p| p.pos).unwrap();
    engine.player.as_mut().unwrap().shield_ticks = 0;
    engine.bullets.push(Bullet::new(
        BulletOwner::Enemy(1),
        Pos::new(pos.x, pos.y - 1),
        Dir::Down,
        speeds::BULLET_SPEED,
        false,
    ));
    tick_n(&mut engine, 10);
    assert_eq!(engine.lives, lives - 1);
    assert!(engine.player.is_some(), "respawn with remaining lives");
    assert!(engine.player.as_ref().unwrap().shield_ticks > 0);
}

#[test]
fn fixed_step_accumulator() {
    let mut engine = playing(1, 32, "acc");
    let before = engine.tick_count;
    engine.tick(100, &InputState::default());
    assert_eq!(engine.tick_count - before, 3, "100ms = three 33ms steps");
    engine.tick(30, &InputState::default());
    assert_eq!(engine.tick_count - before, 3, "30ms is not a full step");
}

// High score persistence ------------------------------------------------------

#[test]
fn high_score_roundtrip_and_garbage_tolerance() {
    assert_eq!(parse_high_score("{\"high_score\": 1234}"), 1234);
    assert_eq!(parse_high_score("nonsense"), 0);
    assert_eq!(parse_high_score(""), 0);

    let path = temp_score_path("highscore");
    let _ = std::fs::remove_file(&path);
    assert_eq!(rust_tanks::game::engine::load_high_score(&path), 0);
    save_high_score(&path, 4321);
    assert_eq!(rust_tanks::game::engine::load_high_score(&path), 4321);
    let _ = std::fs::remove_file(&path);

    // Engine picks the stored record up on creation.
    save_high_score(&path, 999);
    let engine = Engine::new(1, 1, &path);
    assert_eq!(engine.high_score, 999);
    let _ = std::fs::remove_file(&path);
}
