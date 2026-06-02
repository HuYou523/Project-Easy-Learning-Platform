package com.example.easy_study_demo.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import java.io.Serializable;
import java.time.LocalDateTime;
import io.swagger.v3.oas.annotations.media.Schema;
import lombok.Getter;
import lombok.Setter;

/**
 * <p>
 * 用户学习足迹表 - 沉淀用户的阅读进度，实现游戏化打卡反馈
 * </p>
 *
 * @author Developer
 * @since 2026-03-28
 */
@Getter
@Setter
@TableName("user_progress")
@Schema(name = "UserProgress", description = "用户学习足迹表 - 沉淀用户的阅读进度，实现游戏化打卡反馈")
public class UserProgress implements Serializable {

    private static final long serialVersionUID = 1L;

    @Schema(description = "进度记录ID")
    @TableId(value = "id", type = IdType.AUTO)
    private Long id;

    @Schema(description = "关联的用户ID")
    @TableField("user_id")
    private Long userId;

    @Schema(description = "对应的文件/模块ID")
    @TableField("file_id")
    private Long fileId;

    @Schema(description = "用户是否点击了'掌握并进入下一章'")
    @TableField("is_mastered")
    private Boolean isMastered;

    @Schema(description = "掌握时间")
    @TableField("mastered_at")
    private LocalDateTime masteredAt;

    @TableField("created_at")
    private LocalDateTime createdAt;

    @TableField("updated_at")
    private LocalDateTime updatedAt;
}
