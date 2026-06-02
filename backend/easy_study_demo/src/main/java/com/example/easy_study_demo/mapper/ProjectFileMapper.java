package com.example.easy_study_demo.mapper;

import com.example.easy_study_demo.entity.ProjectFile;
import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import org.apache.ibatis.annotations.Mapper;

/**
 * <p>
 * 项目文件表 - 用于在左侧边栏渲染"全局项目地图"和结构化树状图 Mapper 接口
 * </p>
 *
 * @author Developer
 * @since 2026-03-28
 */
@Mapper
public interface ProjectFileMapper extends BaseMapper<ProjectFile> {

}
