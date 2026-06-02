package com.example.easy_study_demo.controller;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.example.easy_study_demo.common.Result;
import com.example.easy_study_demo.entity.TermDictionary;
import com.example.easy_study_demo.mapper.TermDictionaryMapper;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

@Slf4j
@RestController
@RequestMapping("/api/v1/terms")
@RequiredArgsConstructor
@Tag(name = "术语词典接口", description = "全局术语黑话词典，供沉浸式阅读器悬浮提示")
public class TermDictionaryController {

    private final TermDictionaryMapper termDictionaryMapper;

    @Operation(summary = "获取全部术语词典", description = "返回所有术语及其白话文解释，供前端 Tooltip 悬浮提示使用")
    @GetMapping
    public Result<List<TermDictionary>> getAllTerms() {
        List<TermDictionary> terms = termDictionaryMapper.selectList(
                new LambdaQueryWrapper<TermDictionary>().orderByAsc(TermDictionary::getId));
        return Result.success(terms);
    }
}
