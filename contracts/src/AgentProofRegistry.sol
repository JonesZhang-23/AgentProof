// SPDX-License-Identifier: Apache-2.0
pragma solidity 0.8.30;

import {Ownable} from "@openzeppelin/contracts/access/Ownable.sol";
import {Ownable2Step} from "@openzeppelin/contracts/access/Ownable2Step.sol";

/// 项目标识与批次号唯一。只保存摘要，不接收事件正文。
contract AgentProofRegistry is Ownable2Step {
    struct Commitment {
        bytes32 root;
        bytes32 previous;
        uint64 count;
        uint64 timestamp;
    }

    mapping(bytes32 => address) public administrators;
    mapping(bytes32 => mapping(address => bool)) public writers;
    mapping(bytes32 => uint64) public latest;
    mapping(bytes32 => mapping(uint64 => Commitment)) private batches;
    mapping(bytes32 => mapping(bytes32 => bool)) private used;

    error InvalidProject();
    error Unauthorized();
    error InvalidBatch();

    event Registered(bytes32 indexed project, address indexed administrator);
    event WriterChanged(bytes32 indexed project, address indexed writer, bool enabled);
    event Committed(bytes32 indexed project, uint64 indexed batch, bytes32 root, bytes32 previous, uint64 count);

    constructor() Ownable(msg.sender) {}

    function registerProject(bytes32 project, address administrator) external onlyOwner {
        if (project == 0 || administrator == address(0) || administrators[project] != address(0)) {
            revert InvalidProject();
        }
        administrators[project] = administrator;
        emit Registered(project, administrator);
    }

    function authorizeWriter(bytes32 project, address writer) external {
        if (msg.sender != administrators[project] || writer == address(0)) revert Unauthorized();
        writers[project][writer] = true;
        emit WriterChanged(project, writer, true);
    }

    function revokeWriter(bytes32 project, address writer) external {
        if (msg.sender != administrators[project]) revert Unauthorized();
        writers[project][writer] = false;
        emit WriterChanged(project, writer, false);
    }

    function commitRoot(bytes32 project, uint64 batch, bytes32 root, uint64 count, bytes32 previous) external {
        if (!writers[project][msg.sender]) revert Unauthorized();
        uint64 last = latest[project];
        if (count == 0 || root == 0 || batch != last + 1 || previous != batches[project][last].root
            || used[project][root]) revert InvalidBatch();
        used[project][root] = true;
        batches[project][batch] = Commitment(root, previous, count, uint64(block.timestamp));
        latest[project] = batch;
        emit Committed(project, batch, root, previous, count);
    }

    function getCommitment(bytes32 project, uint64 batch) external view returns (Commitment memory) {
        return batches[project][batch];
    }

    function verifyProof(bytes32 project, uint64 batch, bytes32 leaf, uint256 index, bytes32[] calldata siblings)
        external view returns (bool)
    {
        Commitment storage item = batches[project][batch];
        uint256 width = item.count;
        if (index >= width) return false;
        // 有序树保留左右方向。奇数宽度最右节点只允许自身作为兄弟。
        for (uint256 i; i < siblings.length; ++i) {
            bytes32 sibling = siblings[i];
            if (width == 1 || ((index ^ 1) >= width && sibling != leaf)) return false;
            leaf = (index & 1) == 0
                ? keccak256(abi.encodePacked(bytes1(0x01), leaf, sibling))
                : keccak256(abi.encodePacked(bytes1(0x01), sibling, leaf));
            index >>= 1;
            width = (width + 1) >> 1;
        }
        return width == 1 && leaf == item.root;
    }
}

