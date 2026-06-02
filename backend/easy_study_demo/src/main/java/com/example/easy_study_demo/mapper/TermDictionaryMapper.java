package com.example.easy_study_demo.mapper;

import com.example.easy_study_demo.entity.TermDictionary;
import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import org.apache.ibatis.annotations.Mapper;

/**
 * <p>
 * 全局术语字典表 - 存储框架级专有名词的释义 Mapper 接口
 * </p>
 *
 * @author Developer
 * @since 2026-03-28
 */
@Mapper
public interface TermDictionaryMapper extends BaseMapper<TermDictionary> {

}
