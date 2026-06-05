package com.easytest.service;

import com.easytest.model.UserDTO;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.util.UUID;

/**
 * 订单核心服务
 */
@Service
public class OrderService {

    // 假设这些依赖通过构造器注入（此处省略定义以简化测试）
    // private InventoryClient inventoryClient;
    // private UserRepository userRepository;

    /**
     * 核心高危操作：扣款并创建订单
     */
    @Transactional(rollbackFor = Exception.class)
    public String createOrderAndDeduct(UserDTO user, BigDecimal orderAmount) {
        
        // 1. 边界校验
        if (user == null || user.getUserId() == null) {
            throw new IllegalArgumentException("用户信息不能为空");
        }
        
        // 2. 业务校验：余额不足
        if (user.getAccountBalance().compareTo(orderAmount) < 0) {
            throw new RuntimeException("账户余额不足，下单失败");
        }

        // 3. 模拟扣减余额 (状态转换)
        BigDecimal newBalance = user.getAccountBalance().subtract(orderAmount);
        user.setAccountBalance(newBalance);
        
        // 此处应调用 userRepository.update(user);
        
        // 4. 模拟扣减库存 (外部依赖调用)
        // boolean inventorySuccess = inventoryClient.deduct(orderAmount);
        // if (!inventorySuccess) {
        //     throw new RuntimeException("库存扣减失败");
        // }

        return "ORDER_" + UUID.randomUUID().toString();
    }
}