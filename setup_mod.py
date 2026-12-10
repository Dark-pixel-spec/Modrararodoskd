#!/usr/bin/env python3
"""Создаёт весь мод «Симулятор жизни» (Fabric 1.21.1, Java 21)."""
import json
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MOD = "lifesim"
JAVA = "src/main/java/com/lifesim"
RES = "src/main/resources"
ASSETS = f"{RES}/assets/{MOD}"
DATA = f"{RES}/data/{MOD}"
COUNT = 0


def write(rel, text):
    global COUNT
    path = ROOT / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    COUNT += 1
    print("создан", rel)


def write_json(rel, obj):
    write(rel, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def write_png(rel, art, palette):
    global COUNT
    rows = [r.ljust(16, ".")[:16] for r in art]
    rows += ["." * 16] * (16 - len(rows))
    raw = bytearray()
    for row in rows[:16]:
        raw.append(0)
        for ch in row:
            color = palette.get(ch, (0, 0, 0, 0))
            raw.extend(color if len(color) == 4 else (*color, 255))

    def chunk(kind, data):
        body = kind + data
        return (struct.pack(">I", len(data)) + body
                + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", 16, 16, 8, 6, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw)))
           + chunk(b"IEND", b""))
    path = ROOT / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)
    COUNT += 1
    print("создан", rel)


# ----------------------------------------------------------------------
# 1. Файлы сборки
# ----------------------------------------------------------------------
write("gradle.properties", """org.gradle.jvmargs=-Xmx2G
org.gradle.parallel=true

minecraft_version=1.21.1
yarn_mappings=1.21.1+build.3
loader_version=0.16.10

mod_version=1.0.0
maven_group=com.lifesim
archives_base_name=lifesim

fabric_version=0.116.9+1.21.1
""")

write("settings.gradle", """pluginManagement {
    repositories {
        maven {
            name = 'Fabric'
            url = 'https://maven.fabricmc.net/'
        }
        mavenCentral()
        gradlePluginPortal()
    }
}

rootProject.name = 'lifesim'
""")

write("build.gradle", """plugins {
    id 'fabric-loom' version '1.8-SNAPSHOT'
}

version = project.mod_version
group = project.maven_group

base {
    archivesName = project.archives_base_name
}

dependencies {
    minecraft "com.mojang:minecraft:${project.minecraft_version}"
    mappings "net.fabricmc:yarn:${project.yarn_mappings}:v2"
    modImplementation "net.fabricmc:fabric-loader:${project.loader_version}"
    modImplementation "net.fabricmc.fabric-api:fabric-api:${project.fabric_version}"
}

tasks.withType(JavaCompile).configureEach {
    it.options.release = 21
    it.options.encoding = "UTF-8"
}

java {
    sourceCompatibility = JavaVersion.VERSION_21
    targetCompatibility = JavaVersion.VERSION_21
}
""")

write(f"{RES}/fabric.mod.json", """{
  "schemaVersion": 1,
  "id": "lifesim",
  "version": "1.0.0",
  "name": "Симулятор жизни",
  "description": "Возраст, деньги, потребности и профессии.",
  "authors": ["Автор"],
  "license": "MIT",
  "environment": "*",
  "entrypoints": {
    "main": ["com.lifesim.LifeSimMod"],
    "client": ["com.lifesim.client.LifeSimClient"]
  },
  "depends": {
    "fabricloader": ">=0.16.0",
    "minecraft": "~1.21.1",
    "java": ">=21",
    "fabric-api": "*"
  }
}
""")

# ----------------------------------------------------------------------
# 2. Java-код
# ----------------------------------------------------------------------
JAVA_FILES = {}

JAVA_FILES["LifeSimMod.java"] = r"""package com.lifesim;

import com.lifesim.age.AgeManager;
import com.lifesim.block.ModBlocks;
import com.lifesim.command.ModCommands;
import com.lifesim.data.ModAttachments;
import com.lifesim.item.ModItems;
import com.lifesim.job.JobManager;
import com.lifesim.needs.Needs;
import com.lifesim.net.StatsPayload;
import net.fabricmc.api.ModInitializer;
import net.fabricmc.fabric.api.entity.event.v1.ServerPlayerEvents;
import net.fabricmc.fabric.api.networking.v1.PayloadTypeRegistry;
import net.fabricmc.fabric.api.networking.v1.ServerPlayConnectionEvents;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

public class LifeSimMod implements ModInitializer {
    public static final String MOD_ID = "lifesim";
    public static final Logger LOGGER = LoggerFactory.getLogger(MOD_ID);

    @Override
    public void onInitialize() {
        ModAttachments.initialize();
        ModBlocks.initialize();
        ModItems.initialize();

        PayloadTypeRegistry.playS2C().register(StatsPayload.ID, StatsPayload.CODEC);

        ModCommands.register();
        Needs.register();
        JobManager.register();

        ServerPlayConnectionEvents.JOIN.register((handler, sender, server) ->
                AgeManager.apply(handler.getPlayer()));

        ServerPlayerEvents.AFTER_RESPAWN.register((oldPlayer, newPlayer, alive) ->
                AgeManager.apply(newPlayer));

        LOGGER.info("Simulyator zhizni zagruzhen!");
    }
}
"""

JAVA_FILES["age/AgeStage.java"] = r"""package com.lifesim.age;

import net.minecraft.text.Text;

public enum AgeStage {
    BABY("baby", 0.4, 0.6),
    CHILD("child", 0.7, 0.8),
    TEEN("teen", 0.85, 0.95),
    ADULT("adult", 1.0, 1.0);

    private final String id;
    private final double scale;
    private final double speedMultiplier;

    AgeStage(String id, double scale, double speedMultiplier) {
        this.id = id;
        this.scale = scale;
        this.speedMultiplier = speedMultiplier;
    }

    public String getId() {
        return id;
    }

    public double getScale() {
        return scale;
    }

    public double getSpeedMultiplier() {
        return speedMultiplier;
    }

    public Text getDisplayName() {
        return Text.translatable("lifesim.age." + id);
    }

    public AgeStage next() {
        AgeStage[] all = values();
        return all[(ordinal() + 1) % all.length];
    }

    public static AgeStage byId(String id) {
        for (AgeStage stage : values()) {
            if (stage.id.equals(id)) {
                return stage;
            }
        }
        return ADULT;
    }
}
"""

JAVA_FILES["age/AgeManager.java"] = r"""package com.lifesim.age;

import com.lifesim.LifeSimMod;
import com.lifesim.data.ModAttachments;
import net.minecraft.entity.attribute.EntityAttributeInstance;
import net.minecraft.entity.attribute.EntityAttributeModifier;
import net.minecraft.entity.attribute.EntityAttributes;
import net.minecraft.server.network.ServerPlayerEntity;
import net.minecraft.util.Identifier;

public class AgeManager {

    private static final Identifier SPEED_MODIFIER_ID =
            Identifier.of(LifeSimMod.MOD_ID, "age_speed");

    public static AgeStage getStage(ServerPlayerEntity player) {
        String id = player.getAttachedOrElse(ModAttachments.AGE_STAGE, AgeStage.ADULT.getId());
        return AgeStage.byId(id);
    }

    public static void setStage(ServerPlayerEntity player, AgeStage stage) {
        player.setAttached(ModAttachments.AGE_STAGE, stage.getId());
        apply(player);
    }

    public static void apply(ServerPlayerEntity player) {
        AgeStage stage = getStage(player);

        EntityAttributeInstance scale = player.getAttributeInstance(EntityAttributes.GENERIC_SCALE);
        if (scale != null) {
            scale.setBaseValue(stage.getScale());
        }

        EntityAttributeInstance speed = player.getAttributeInstance(EntityAttributes.GENERIC_MOVEMENT_SPEED);
        if (speed != null) {
            speed.removeModifier(SPEED_MODIFIER_ID);
            double change = stage.getSpeedMultiplier() - 1.0;
            if (change != 0.0) {
                speed.addTemporaryModifier(new EntityAttributeModifier(
                        SPEED_MODIFIER_ID,
                        change,
                        EntityAttributeModifier.Operation.ADD_MULTIPLIED_TOTAL
                ));
            }
        }
    }
}
"""

JAVA_FILES["data/ModAttachments.java"] = r"""package com.lifesim.data;

import com.lifesim.LifeSimMod;
import com.lifesim.age.AgeStage;
import com.lifesim.job.Job;
import com.mojang.serialization.Codec;
import net.fabricmc.fabric.api.attachment.v1.AttachmentRegistry;
import net.fabricmc.fabric.api.attachment.v1.AttachmentType;
import net.minecraft.util.Identifier;

public class ModAttachments {

    public static final AttachmentType<String> AGE_STAGE = AttachmentRegistry.<String>builder()
            .persistent(Codec.STRING)
            .copyOnDeath()
            .initializer(() -> AgeStage.ADULT.getId())
            .buildAndRegister(Identifier.of(LifeSimMod.MOD_ID, "age_stage"));

    public static final AttachmentType<String> JOB = AttachmentRegistry.<String>builder()
            .persistent(Codec.STRING)
            .copyOnDeath()
            .initializer(() -> Job.NONE.getId())
            .buildAndRegister(Identifier.of(LifeSimMod.MOD_ID, "job"));

    public static final AttachmentType<Integer> BALANCE = AttachmentRegistry.<Integer>builder()
            .persistent(Codec.INT)
            .copyOnDeath()
            .initializer(() -> 0)
            .buildAndRegister(Identifier.of(LifeSimMod.MOD_ID, "balance"));

    // Энергия и жажда после смерти сбрасываются на максимум (100)
    public static final AttachmentType<Integer> ENERGY = AttachmentRegistry.<Integer>builder()
            .persistent(Codec.INT)
            .initializer(() -> 100)
            .buildAndRegister(Identifier.of(LifeSimMod.MOD_ID, "energy"));

    public static final AttachmentType<Integer> THIRST = AttachmentRegistry.<Integer>builder()
            .persistent(Codec.INT)
            .initializer(() -> 100)
            .buildAndRegister(Identifier.of(LifeSimMod.MOD_ID, "thirst"));

    public static void initialize() {
    }
}
"""

JAVA_FILES["economy/Economy.java"] = r"""package com.lifesim.economy;

import com.lifesim.data.ModAttachments;
import net.minecraft.server.network.ServerPlayerEntity;

public class Economy {

    public static int get(ServerPlayerEntity player) {
        return player.getAttachedOrElse(ModAttachments.BALANCE, 0);
    }

    public static void add(ServerPlayerEntity player, int amount) {
        long value = (long) get(player) + (long) amount;
        if (value < 0) {
            value = 0;
        }
        if (value > Integer.MAX_VALUE) {
            value = Integer.MAX_VALUE;
        }
        player.setAttached(ModAttachments.BALANCE, (int) value);
    }
}
"""

JAVA_FILES["needs/Needs.java"] = r"""package com.lifesim.needs;

import com.lifesim.data.ModAttachments;
import com.lifesim.net.StatsSync;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerTickEvents;
import net.minecraft.entity.effect.StatusEffectInstance;
import net.minecraft.entity.effect.StatusEffects;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.network.ServerPlayerEntity;

public class Needs {
    public static final int MAX = 100;

    public static int getEnergy(ServerPlayerEntity player) {
        return player.getAttachedOrElse(ModAttachments.ENERGY, MAX);
    }

    public static int getThirst(ServerPlayerEntity player) {
        return player.getAttachedOrElse(ModAttachments.THIRST, MAX);
    }

    public static void addEnergy(ServerPlayerEntity player, int delta) {
        int value = Math.max(0, Math.min(MAX, getEnergy(player) + delta));
        player.setAttached(ModAttachments.ENERGY, value);
    }

    public static void addThirst(ServerPlayerEntity player, int delta) {
        int value = Math.max(0, Math.min(MAX, getThirst(player) + delta));
        player.setAttached(ModAttachments.THIRST, value);
    }

    public static void register() {
        ServerTickEvents.END_SERVER_TICK.register(Needs::onServerTick);
    }

    private static void onServerTick(MinecraftServer server) {
        int tick = server.getTicks();
        boolean everySecond = tick % 20 == 0;
        int second = tick / 20;

        for (ServerPlayerEntity player : server.getPlayerManager().getPlayerList()) {
            if (everySecond) {
                updatePlayer(player, second);
            }
            if (tick % 10 == 0) {
                StatsSync.send(player);
            }
        }
    }

    private static void updatePlayer(ServerPlayerEntity player, int second) {
        if (player.isCreative() || player.isSpectator()) {
            return;
        }

        // Во сне энергия быстро восстанавливается
        if (player.isSleeping()) {
            addEnergy(player, 12);
            return;
        }

        boolean sprinting = player.isSprinting();

        // Жажда: -1 раз в 15 сек (при беге раз в 3 сек)
        if (second % (sprinting ? 3 : 15) == 0) {
            addThirst(player, -1);
        }
        // Энергия: -1 раз в 40 сек (при беге раз в 4 сек)
        if (second % (sprinting ? 4 : 40) == 0) {
            addEnergy(player, -1);
        }

        if (getEnergy(player) <= 10) {
            player.addStatusEffect(new StatusEffectInstance(StatusEffects.SLOWNESS, 60, 1, true, false, true));
        }
        if (getThirst(player) <= 10) {
            player.addStatusEffect(new StatusEffectInstance(StatusEffects.WEAKNESS, 60, 0, true, false, true));
        }
        if (getThirst(player) <= 0 && second % 4 == 0 && player.getHealth() > 2.0f) {
            player.damage(player.getServerWorld().getDamageSources().starve(), 1.0f);
        }
    }
}
"""

JAVA_FILES["job/Job.java"] = r"""package com.lifesim.job;

import net.minecraft.text.Text;

public enum Job {
    NONE("none"),
    MINER("miner"),
    LUMBERJACK("lumberjack"),
    COURIER("courier");

    private final String id;

    Job(String id) {
        this.id = id;
    }

    public String getId() {
        return id;
    }

    public Text getDisplayName() {
        return Text.translatable("lifesim.job." + id);
    }

    public static Job byId(String id) {
        for (Job job : values()) {
            if (job.id.equals(id)) {
                return job;
            }
        }
        return NONE;
    }
}
"""

JAVA_FILES["job/JobManager.java"] = r"""package com.lifesim.job;

import com.lifesim.block.ModBlocks;
import com.lifesim.data.ModAttachments;
import com.lifesim.economy.Economy;
import com.lifesim.item.ModItems;
import com.lifesim.item.ParcelItem;
import com.lifesim.needs.Needs;
import net.fabricmc.fabric.api.event.player.PlayerBlockBreakEvents;
import net.fabricmc.fabric.api.event.player.UseBlockCallback;
import net.minecraft.block.BlockState;
import net.minecraft.registry.tag.BlockTags;
import net.minecraft.server.network.ServerPlayerEntity;
import net.minecraft.text.ClickEvent;
import net.minecraft.text.MutableText;
import net.minecraft.text.Text;
import net.minecraft.util.ActionResult;
import net.minecraft.util.Formatting;
import net.minecraft.util.Hand;
import net.minecraft.util.math.random.Random;

public class JobManager {

    public static Job getJob(ServerPlayerEntity player) {
        return Job.byId(player.getAttachedOrElse(ModAttachments.JOB, Job.NONE.getId()));
    }

    public static void setJob(ServerPlayerEntity player, Job job) {
        player.setAttached(ModAttachments.JOB, job.getId());
    }

    public static void register() {
        // Зарплата за добытые блоки
        PlayerBlockBreakEvents.AFTER.register((world, player, pos, state, blockEntity) -> {
            if (world.isClient()) {
                return;
            }
            if (!(player instanceof ServerPlayerEntity serverPlayer)) {
                return;
            }
            if (serverPlayer.isCreative()) {
                return;
            }
            int pay = salaryFor(getJob(serverPlayer), state);
            if (pay <= 0) {
                return;
            }
            if (Needs.getEnergy(serverPlayer) <= 5) {
                serverPlayer.sendMessage(Text.translatable("lifesim.job.tired"), true);
                return;
            }
            Economy.add(serverPlayer, pay);
            Needs.addEnergy(serverPlayer, -2);
            serverPlayer.sendMessage(Text.translatable("lifesim.job.salary", pay), true);
        });

        // ПКМ по блоку «Биржа труда» открывает меню
        UseBlockCallback.EVENT.register((player, world, hand, hitResult) -> {
            if (hand != Hand.MAIN_HAND || player.isSneaking()) {
                return ActionResult.PASS;
            }
            if (!world.getBlockState(hitResult.getBlockPos()).isOf(ModBlocks.JOB_BOARD)) {
                return ActionResult.PASS;
            }
            if (!world.isClient() && player instanceof ServerPlayerEntity serverPlayer) {
                sendMenu(serverPlayer);
            }
            return ActionResult.SUCCESS;
        });
    }

    private static int salaryFor(Job job, BlockState state) {
        if (job == Job.MINER) {
            if (state.isIn(BlockTags.DIAMOND_ORES)) return 30;
            if (state.isIn(BlockTags.EMERALD_ORES)) return 25;
            if (state.isIn(BlockTags.GOLD_ORES)) return 8;
            if (state.isIn(BlockTags.LAPIS_ORES)) return 6;
            if (state.isIn(BlockTags.IRON_ORES)) return 5;
            if (state.isIn(BlockTags.REDSTONE_ORES)) return 4;
            if (state.isIn(BlockTags.COPPER_ORES)) return 3;
            if (state.isIn(BlockTags.COAL_ORES)) return 3;
            if (state.isIn(BlockTags.BASE_STONE_OVERWORLD)) return 1;
        } else if (job == Job.LUMBERJACK) {
            if (state.isIn(BlockTags.LOGS)) return 2;
        }
        return 0;
    }

    public static void sendMenu(ServerPlayerEntity player) {
        player.sendMessage(Text.translatable("lifesim.job.menu.title")
                .formatted(Formatting.GOLD, Formatting.BOLD), false);
        player.sendMessage(Text.translatable("lifesim.job.current", getJob(player).getDisplayName())
                .formatted(Formatting.GRAY), false);
        for (Job job : Job.values()) {
            player.sendMessage(button(job.getDisplayName(), "/job set " + job.getId()), false);
        }
        player.sendMessage(button(Text.translatable("lifesim.job.menu.parcel"), "/job parcel"), false);
    }

    private static MutableText button(Text label, String command) {
        return Text.literal("[ ")
                .append(label)
                .append(Text.literal(" ]"))
                .styled(style -> style
                        .withColor(Formatting.GREEN)
                        .withClickEvent(new ClickEvent(ClickEvent.Action.RUN_COMMAND, command)));
    }

    public static void giveParcel(ServerPlayerEntity player) {
        if (getJob(player) != Job.COURIER) {
            player.sendMessage(Text.translatable("lifesim.job.not_courier"), false);
            return;
        }
        if (player.getInventory().count(ModItems.PARCEL) > 0) {
            player.sendMessage(Text.translatable("lifesim.job.has_parcel"), false);
            return;
        }
        Random random = player.getRandom();
        double angle = random.nextDouble() * Math.PI * 2.0;
        int distance = random.nextBetween(80, 250);
        int targetX = (int) Math.round(player.getX() + Math.cos(angle) * distance);
        int targetZ = (int) Math.round(player.getZ() + Math.sin(angle) * distance);
        int reward = 20 + distance / 5;

        player.getInventory().offerOrDrop(ParcelItem.create(targetX, targetZ, reward));
        player.sendMessage(Text.translatable("lifesim.job.parcel_given", targetX, targetZ, distance), false);
    }
}
"""

JAVA_FILES["block/ModBlocks.java"] = r"""package com.lifesim.block;

import com.lifesim.LifeSimMod;
import net.minecraft.block.AbstractBlock;
import net.minecraft.block.Block;
import net.minecraft.block.sound.BlockSoundGroup;
import net.minecraft.item.BlockItem;
import net.minecraft.item.Item;
import net.minecraft.registry.Registries;
import net.minecraft.registry.Registry;
import net.minecraft.util.Identifier;

public class ModBlocks {

    public static final B
