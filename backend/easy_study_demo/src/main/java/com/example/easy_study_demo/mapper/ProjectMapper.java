package com.example.easy_study_demo.mapper;

import com.example.easy_study_demo.entity.Project;
import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import org.apache.ibatis.annotations.Mapper;

/**
 * <p>
 * 项目主表 - 记录用户输入的 GitHub 仓库基础信息以及大模型结论 Mapper 接口
 * </p>
 *
 * @author Developer
 * @since 2026-03-28
 */
@Mapper
public interface ProjectMapper extends BaseMapper<Project> {

}
