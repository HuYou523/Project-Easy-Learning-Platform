package com.example.easy_study_demo.service.impl;

import com.example.easy_study_demo.entity.UserProgress;
import com.example.easy_study_demo.mapper.UserProgressMapper;
import com.example.easy_study_demo.service.IUserProgressService;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import org.springframework.stereotype.Service;

/**
 * <p>
 * 用户学习足迹表 - 沉淀用户的阅读进度，实现游戏化打卡反馈 服务实现类
 * </p>
 *
 * @author Developer
 * @since 2026-03-28
 */
@Service
public class UserProgressServiceImpl extends ServiceImpl<UserProgressMapper, UserProgress> implements IUserProgressService {

}
