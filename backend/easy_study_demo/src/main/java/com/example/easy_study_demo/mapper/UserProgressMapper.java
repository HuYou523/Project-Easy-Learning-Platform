package com.example.easy_study_demo.mapper;

import com.example.easy_study_demo.entity.UserProgress;
import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import org.apache.ibatis.annotations.Mapper;

/**
 * <p>
 * 用户学习足迹表 - 沉淀用户的阅读进度，实现游戏化打卡反馈 Mapper 接口
 * </p>
 *
 * @author Developer
 * @since 2026-03-28
 */
@Mapper
public interface UserProgressMapper extends BaseMapper<UserProgress> {

}
