//! Entities: player, enemies, bullets, power-ups, and visual effects.
//!
//! All logic here is pure data + small helpers; the engine owns the world.

use crate::game::map::Tile;
use crate::game::types::{Dir, Pos};

/// Simulation speed constants, expressed in ticks (30 Hz fixed step).
pub mod speeds {
    /// Ticks between player tank moves.
    pub const PLAYER_MOVE_TICKS: u32 = 5;
    /// Ticks between basic enemy moves.
    pub const BASIC_MOVE_TICKS: u32 = 9;
    /// Ticks between fast enemy moves.
    pub const FAST_MOVE_TICKS: u32 = 6;
    /// Ticks between power enemy moves.
    pub const POWER_MOVE_TICKS: u32 = 7;
    /// Bullet speed in quarter-tiles per tick.
    pub const BULLET_SPEED: i32 = 3;
    /// Fast bullet (gun level 1+) speed in quarter-tiles per tick.
    pub const BULLET_SPEED_FAST: i32 = 5;
    /// Ticks between player shots.
    pub const PLAYER_SHOOT_COOLDOWN: u32 = 8;
    /// Spawn shield duration in ticks (~3 s).
    pub const SPAWN_SHIELD_TICKS: u32 = 90;
    /// Helmet power-up duration (~8 s).
    pub const HELMET_TICKS: u32 = 240;
    /// Timer power-up: enemy freeze duration (~6 s).
    pub const FREEZE_TICKS: u32 = 180;
    /// Shovel power-up: steel base wall duration (~10 s).
    pub const SHOVEL_TICKS: u32 = 300;
    /// Explosion effect duration in ticks.
    pub const EXPLOSION_TICKS: u32 = 12;
}

/// The player tank.
#[derive(Debug, Clone)]
pub struct Player {
    pub pos: Pos,
    pub dir: Dir,
    /// Ticks until the next allowed move.
    pub move_timer: u32,
    /// Ticks until the next allowed shot.
    pub shoot_timer: u32,
    /// Gun upgrade level, 0..=3.
    pub gun_level: u8,
    /// Shield (invulnerability) ticks remaining.
    pub shield_ticks: u32,
    /// Ice slide steps remaining (tank keeps its direction).
    pub slide: u8,
    /// Ticks since spawn, used for the spawn blink animation.
    pub age: u32,
}

impl Player {
    pub fn new(pos: Pos) -> Self {
        Self {
            pos,
            dir: Dir::Up,
            move_timer: 0,
            shoot_timer: 0,
            gun_level: 0,
            shield_ticks: speeds::SPAWN_SHIELD_TICKS,
            slide: 0,
            age: 0,
        }
    }

    /// Max bullets the player may have in flight at once.
    pub fn max_bullets(&self) -> usize {
        if self.gun_level >= 2 {
            2
        } else {
            1
        }
    }

    /// Bullet speed for the current gun level.
    pub fn bullet_speed(&self) -> i32 {
        if self.gun_level >= 1 {
            speeds::BULLET_SPEED_FAST
        } else {
            speeds::BULLET_SPEED
        }
    }

    /// Whether this gun level pierces steel.
    pub fn pierces_steel(&self) -> bool {
        self.gun_level >= 3
    }
}

/// Enemy classes and their stats.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum EnemyKind {
    Basic,
    Fast,
    Power,
    Armored,
}

impl EnemyKind {
    pub fn score(self) -> u32 {
        match self {
            EnemyKind::Basic => 100,
            EnemyKind::Fast => 200,
            EnemyKind::Power => 300,
            EnemyKind::Armored => 400,
        }
    }

    pub fn max_hp(self) -> u8 {
        match self {
            EnemyKind::Armored => 4,
            _ => 1,
        }
    }

    pub fn move_ticks(self) -> u32 {
        match self {
            EnemyKind::Basic => speeds::BASIC_MOVE_TICKS,
            EnemyKind::Fast => speeds::FAST_MOVE_TICKS,
            EnemyKind::Power => speeds::POWER_MOVE_TICKS,
            EnemyKind::Armored => speeds::BASIC_MOVE_TICKS,
        }
    }

    /// Whether enemy bullets are fast.
    pub fn fast_bullets(self) -> bool {
        matches!(self, EnemyKind::Power | EnemyKind::Fast)
    }
}

/// An enemy tank on the field.
#[derive(Debug, Clone)]
pub struct Enemy {
    pub id: u64,
    pub kind: EnemyKind,
    pub hp: u8,
    pub pos: Pos,
    pub dir: Dir,
    pub move_timer: u32,
    pub shoot_timer: u32,
    /// Ticks until the AI reconsiders its direction.
    pub think_timer: u32,
    /// Ticks until the AI may fire again.
    pub fire_cooldown: u32,
    /// Bonus tank: drops a power-up when destroyed and blinks on screen.
    pub marked: bool,
    /// Ice slide steps remaining.
    pub slide: u8,
    /// Spawn shield-ish grace: enemies are briefly immobile after spawning.
    pub spawn_grace: u32,
}

impl Enemy {
    pub fn new(id: u64, kind: EnemyKind, pos: Pos, marked: bool) -> Self {
        Self {
            id,
            kind,
            hp: kind.max_hp(),
            pos,
            dir: Dir::Down,
            move_timer: kind.move_ticks(),
            shoot_timer: 0,
            think_timer: 0,
            fire_cooldown: 20,
            marked,
            slide: 0,
            spawn_grace: 30,
        }
    }
}

/// Who fired a bullet.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BulletOwner {
    Player,
    Enemy(u64),
}

/// A bullet in flight. Position is in quarter-tile units for smooth motion
/// while keeping the simulation integer-exact and deterministic.
#[derive(Debug, Clone)]
pub struct Bullet {
    pub owner: BulletOwner,
    /// X position in quarter-tiles.
    pub qx: i32,
    /// Y position in quarter-tiles.
    pub qy: i32,
    pub dir: Dir,
    pub speed: i32,
    /// Player bullets from a gun level 3 pierce steel.
    pub pierces_steel: bool,
}

impl Bullet {
    pub fn new(owner: BulletOwner, pos: Pos, dir: Dir, speed: i32, pierces_steel: bool) -> Self {
        Self {
            owner,
            qx: pos.x as i32 * 4 + 2,
            qy: pos.y as i32 * 4 + 2,
            dir,
            speed,
            pierces_steel,
        }
    }

    /// Tile the bullet currently occupies.
    pub fn tile(&self) -> Pos {
        Pos::new((self.qx.max(0) / 4) as u32, (self.qy.max(0) / 4) as u32)
    }

    /// Advance one tick; returns nothing, collisions are resolved by engine.
    pub fn advance(&mut self) {
        let (dx, dy) = self.dir.delta();
        self.qx += dx * self.speed;
        self.qy += dy * self.speed;
    }

    pub fn out_of_bounds(&self, w: u32, h: u32) -> bool {
        self.qx < 0 || self.qy < 0 || self.qx >= w as i32 * 4 || self.qy >= h as i32 * 4
    }
}

/// Six collectible power-ups.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PowerUpKind {
    Star,
    Helmet,
    Timer,
    Shovel,
    Grenade,
    ExtraLife,
}

impl PowerUpKind {
    pub const ALL: [PowerUpKind; 6] = [
        PowerUpKind::Star,
        PowerUpKind::Helmet,
        PowerUpKind::Timer,
        PowerUpKind::Shovel,
        PowerUpKind::Grenade,
        PowerUpKind::ExtraLife,
    ];

    /// Short label used by the HUD legend.
    pub fn label(self) -> &'static str {
        match self {
            PowerUpKind::Star => "STAR: gun up",
            PowerUpKind::Helmet => "HELMET: shield",
            PowerUpKind::Timer => "TIMER: freeze",
            PowerUpKind::Shovel => "SHOVEL: steel base",
            PowerUpKind::Grenade => "GRENADE: blast",
            PowerUpKind::ExtraLife => "1UP: extra life",
        }
    }
}

/// A power-up lying on the map.
#[derive(Debug, Clone)]
pub struct PowerUp {
    pub kind: PowerUpKind,
    pub pos: Pos,
    /// Ticks remaining before it vanishes (~15 s).
    pub ttl: u32,
}

/// Short-lived visual effect (explosion).
#[derive(Debug, Clone)]
pub struct Effect {
    pub pos: Pos,
    pub ticks_left: u32,
    pub big: bool,
}

/// Whether a tank may occupy a tile, given the map and other tanks.
pub fn tile_walkable(map_tile: Tile) -> bool {
    !map_tile.blocks_tanks()
}
